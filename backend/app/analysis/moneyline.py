"""Moneyline view: what Vegas says for every game this week, plus key team stats. No predictions.

(A backtest of 2025-26 showed our own stats-based win model was clearly worse than the moneyline, so the
app shows the market's numbers and gives the stats as context.)

All team stats use regular-season games *before* the selected week. Ranks: 1 = best in the NFL.
"""
import numpy as np
import pandas as pd

from .. import db
from . import matchups, tdscorers

STAT_KEYS = ["record", "last3", "sos_record", "ppg", "pa_pg", "off_epa", "def_epa", "pass_ypg", "rush_ypg", "to_diff"]


def american_to_prob(ml) -> float | None:
    """Win probability implied by American odds, still including the bookmaker's margin."""
    if ml is None or pd.isna(ml):
        return None
    return 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)


def no_vig(home_ml, away_ml) -> tuple[float | None, float | None]:
    """Each side's implied win probability with the bookmaker's margin removed (they sum to 100%)."""
    h, a = american_to_prob(home_ml), american_to_prob(away_ml)
    if h is None or a is None:
        return None, None
    return h / (h + a), a / (h + a)


def _rank(s: pd.Series, higher_is_better: bool = True) -> pd.Series:
    return s.rank(ascending=not higher_is_better, method="min").astype("Int64")


def _opponent_adjusted_epa(pbp: pd.DataFrame) -> pd.DataFrame:
    """Offense EPA/play and defense EPA/play allowed per team, adjusted for opponents faced."""
    p = pbp[pbp["play_type"].isin(["run", "pass"]) & pbp["epa"].notna() & pbp["posteam"].notna()]
    games = p.groupby(["game_id", "posteam", "defteam"])["epa"].mean().reset_index()
    games.columns = ["game_id", "team", "opp", "off"]
    games = games.merge(games[["game_id", "team", "off"]].rename(columns={"team": "opp", "off": "dfn"}),
                        on=["game_id", "opp"])
    off = pd.Series(0.0, index=sorted(games["team"].unique()))
    dfn = off.copy()
    for _ in range(25):  # iterate: credit each game relative to the opponent's strength
        off = (games["off"] - games["opp"].map(dfn)).groupby(games["team"]).mean()
        off -= off.mean()
        dfn = (games["dfn"] - games["opp"].map(off)).groupby(games["team"]).mean()
        dfn -= dfn.mean()
    return pd.DataFrame({"off_epa": off, "def_epa": dfn})


def _record(w, l, t) -> str:
    return f"{w}-{l}" + (f"-{t}" if t else "")


def _recent_schedule(side: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """How hard each team's last n games were: those opponents' combined record this season.

    Each opponent's games against the team itself are left out, so a team's own wins don't make its opponents
    look worse. Rank 1 = hardest recent schedule.
    """
    rows = {}
    for team, g in side.groupby("team"):
        w = l = t = 0
        games = []
        for r in g.tail(n).itertuples():
            res = side.loc[(side["team"] == r.opp) & (side["opp"] != team), "res"]
            ow, ol, ot = int((res == "W").sum()), int((res == "L").sum()), int((res == "T").sum())
            w, l, t = w + ow, l + ol, t + ot
            games.append({"opp": r.opp, "home": bool(r.home), "record": _record(ow, ol, ot)})
        played = w + l + t
        rows[team] = {"sos_record": _record(w, l, t) if played else None,
                      "sos_pct": (w + 0.5 * t) / played if played else np.nan, "sos_games": games}
    return pd.DataFrame.from_dict(rows, orient="index")


def team_stats(season: int, through: int) -> pd.DataFrame:
    """One row per team: record, scoring, efficiency, yardage and turnovers, each with an NFL rank."""
    if through < 1:
        return pd.DataFrame()
    sched = db.query_df(
        "SELECT game_id, week, home_team, away_team, home_score, away_score FROM schedule "
        "WHERE season = ? AND game_type = 'REG' AND week <= ? AND home_score IS NOT NULL ORDER BY week", [season, through])
    if sched.empty:
        return pd.DataFrame()
    side = pd.concat([
        sched.assign(team=sched.home_team, pf=sched.home_score, pa=sched.away_score),
        sched.assign(team=sched.away_team, pf=sched.away_score, pa=sched.home_score),
    ]).sort_values("week")
    side["res"] = np.select([side.pf > side.pa, side.pf < side.pa], ["W", "L"], "T")
    side["home"] = side["team"] == side["home_team"]
    side["opp"] = np.where(side["home"], side["away_team"], side["home_team"])
    by = side.groupby("team")

    def record(r):
        return _record((r == "W").sum(), (r == "L").sum(), (r == "T").sum())

    out = pd.DataFrame({
        "record": by["res"].agg(record),
        "last3": by["res"].agg(lambda r: " ".join(r.tail(3))),
        "win_pct": by["res"].agg(lambda r: ((r == "W").sum() + 0.5 * (r == "T").sum()) / len(r)),
        "ppg": by["pf"].mean().round(1),
        "pa_pg": by["pa"].mean().round(1),
    }).join(_recent_schedule(side))

    pbp = db.query_df("SELECT game_id, posteam, defteam, play_type, epa FROM pbp "
                      "WHERE season = ? AND season_type = 'REG' AND week <= ?", [season, through])
    if "epa" in pbp and pbp["epa"].notna().any():
        out = out.join(_opponent_adjusted_epa(pbp).round(3))

    pw = db.query_df(
        "SELECT team, opponent_team, game_id, passing_yards, rushing_yards, passing_interceptions, sack_fumbles_lost, "
        "rushing_fumbles_lost, receiving_fumbles_lost FROM player_week "
        "WHERE season = ? AND season_type = 'REG' AND week <= ?", [season, through])
    if not pw.empty:
        pw["giveaways"] = pw[["passing_interceptions", "sack_fumbles_lost", "rushing_fumbles_lost",
                              "receiving_fumbles_lost"]].fillna(0).sum(axis=1)
        t = pw.groupby(["team", "game_id"]).agg(pass_y=("passing_yards", "sum"), rush_y=("rushing_yards", "sum"),
                                                give=("giveaways", "sum")).reset_index()
        take = pw.groupby(["opponent_team", "game_id"])["giveaways"].sum().rename("take")
        t = t.join(take, on=["team", "game_id"]).fillna({"take": 0})
        g = t.groupby("team")
        out = out.join(pd.DataFrame({
            "pass_ypg": g["pass_y"].mean().round(1), "rush_ypg": g["rush_y"].mean().round(1),
            "to_diff": (g["take"].sum() - g["give"].sum()).astype(int),
        }))

    ranks = {"win_pct": True, "sos_pct": True, "ppg": True, "pa_pg": False, "off_epa": True, "def_epa": False,
             "pass_ypg": True, "rush_ypg": True, "to_diff": True}
    for col, higher in ranks.items():
        if col in out:
            out[f"{col}_rank"] = _rank(out[col], higher)
    return out


def _depth_chart_qb(season: int, team: str) -> dict | None:
    """Highest QB on Sleeper's depth chart who isn't out/IR (Sleeper's depth chart is updated during the week)."""
    if not db.table_exists("sleeper_status"):
        return None
    cols = {c for c in db.query_df("SELECT * FROM sleeper_status LIMIT 0").columns}
    if "depth_chart_order" not in cols:
        return None
    q = db.query_df(
        "SELECT full_name, injury_status, injury_body_part, depth_chart_order FROM sleeper_status "
        "WHERE season = ? AND team = ? AND position = 'QB' AND depth_chart_order IS NOT NULL "
        "ORDER BY depth_chart_order", [season, team])
    for r in q.itertuples():
        status = tdscorers.SLEEPER_STATUS.get(r.injury_status)
        if status not in tdscorers.UNAVAILABLE:
            return {"name": r.full_name, "status": status, "injury": r.injury_body_part if status else None,
                    "source": "Sleeper depth chart"}
    return None


def _starting_qb(season: int, week: int, team: str, live: bool) -> dict | None:
    """This week's starting QB.

    Current week: the top healthy QB on Sleeper's depth chart (catches trades and injuries during the week).
    Otherwise, or if Sleeper has no depth chart: the QB with the most pass attempts in the team's latest game.
    """
    if live:
        qb = _depth_chart_qb(season, team)
        if qb:
            return qb
    q = db.query_df(
        "SELECT player_id, player_display_name AS player_name, position, attempts, week FROM player_week "
        "WHERE season = ? AND team = ? AND position = 'QB' AND week < ? AND season_type = 'REG' "
        "ORDER BY week DESC, attempts DESC", [season, team, week])
    if q.empty:
        return None
    top = q.iloc[0]
    _, info = tdscorers._availability(season, week, team)
    if live:
        tdscorers._apply_sleeper(season, team, q.drop_duplicates("player_id").set_index("player_id"), info)
    st = info.get(top["player_id"], {})
    return {"name": top["player_name"], "status": st.get("status"), "injury": st.get("injury"),
            "source": st.get("source") or "last game"}


def decimal_odds(ml) -> float | None:
    """American odds -> decimal odds (total return per 1 staked): +195 -> 2.95, -238 -> 1.42."""
    if ml is None or pd.isna(ml):
        return None
    return round(1 + ml / 100 if ml > 0 else 1 + 100 / -ml, 2)


def week_odds(season: int, week: int) -> list[dict]:
    games = matchups.schedule(season, week)
    if games.empty:
        return []
    stats = team_stats(season, week - 1)
    live = week == matchups.current_week(season)[0]

    def team_block(team, ml, prob, implied, score):
        s = stats.loc[team].to_dict() if not stats.empty and team in stats.index else {}
        clean = {k: (None if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA else
                     int(v) if isinstance(v, (np.integer,)) else float(v) if isinstance(v, np.floating) else v)
                 for k, v in s.items()}
        return {"team": team, "moneyline": None if pd.isna(ml) else int(ml), "decimal_odds": decimal_odds(ml),
                "win_prob": None if prob is None else round(prob, 3),
                "implied_pts": None if implied is None else round(implied, 1),
                "score": None if pd.isna(score) else int(score),
                "qb": _starting_qb(season, week, team, live), "stats": clean}

    out = []
    for g in games.itertuples():
        hp, ap = no_vig(g.home_moneyline, g.away_moneyline)
        out.append({
            "game_id": g.game_id, "gameday": g.gameday, "gametime": g.gametime,
            "spread_line": None if pd.isna(g.spread_line) else float(g.spread_line),
            "total_line": None if pd.isna(g.total_line) else float(g.total_line),
            "away": team_block(g.away_team, g.away_moneyline, ap,
                               matchups._implied(g.total_line, g.spread_line, False), g.away_score),
            "home": team_block(g.home_team, g.home_moneyline, hp,
                               matchups._implied(g.total_line, g.spread_line, True), g.home_score),
        })
    return out
