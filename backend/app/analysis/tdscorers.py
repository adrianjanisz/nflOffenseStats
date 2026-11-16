"""Anytime touchdown outlook for one game: who is most likely to score a rushing/receiving TD.

Model (every step uses only games before the selected week, in the chosen window):

1. Team expected TDs.
   - With a Vegas line: implied points x league offensive TDs per point. In a backtest of weeks 3-9
     of 2026, Vegas alone predicted team TDs better than our red zone stats or a blend of the two.
   - Without a line: red zone TDs + TDs from outside the red zone, where
       red zone TDs   = avg(team RZ drives/g, opponent RZ drives allowed/g)
                        x avg(team RZ TD%, opponent RZ TD% allowed), both TD% pulled toward the league
                        average (RZ TD% barely carries over from one month to the next).
       outside-RZ TDs = avg(team long TDs/g, opponent long TDs allowed/g).
   The red zone / outside split always comes from the stats; Vegas only sets the total.
2. Who's available: players on the team's active roster for the week. Anyone on reserve/IR, inactive,
   or listed Out/Doubtful on the injury report is removed and their work goes to the players still
   available. Questionable players (and players who missed practice before a game status is set) stay
   in, flagged. Without roster data, falls back to players who played in the team's latest game.
   Players who joined by trade or signing count their games with previous teams too (as per-game rates
   scaled to this team's games), so they aren't invisible until they build a history with the new team.
3. Each available player's share:
   - Red zone part: carries and targets, each weighted by how often that kind of red zone play scores
     league-wide, then adjusted for how much the opponent funnels red zone work to the player's
     position compared with the league (pulled halfway toward neutral for small samples).
   - Outside-RZ part: share of the team's rushing + receiving yards (big-play ability).
4. Player expected TDs = team RZ TDs x RZ share + team outside-RZ TDs x yards share, then pulled 30%
   toward the league average for the position (the raw numbers were overconfident at both ends).
   Chance to score = 1 - e^(-expected TDs)  (Poisson: at least one TD).

Passing TDs don't count for the quarterback; QBs can only score here by running.
"""
import numpy as np
import pandas as pd

from .. import db
from . import matchups, redzone
from ..teams import last_name_key, name_key
from .common import positions, team_games

POSITIONS = ["QB", "RB", "WR", "TE"]
FACTOR_SHRINK = 0.5        # how much of the opponent's position tendency to trust (0 = ignore, 1 = fully)
PLAYER_SHRINK = 0.3        # pull each player's projection this far toward the position average
TD_PCT_PRIOR_DRIVES = 20   # RZ TD% is treated as if it had this many extra league-average drives

UNAVAILABLE = {"Out", "Doubtful", "Reserve/IR", "Reserve/PUP", "Suspended", "Inactive"}
# Sleeper's live injury status (updated through game day, incl. inactives) -> our labels
SLEEPER_STATUS = {"Out": "Out", "IR": "Reserve/IR", "PUP": "Reserve/PUP", "Sus": "Suspended",
                  "Doubtful": "Doubtful", "Questionable": "Questionable", "COV": "Out"}
ROSTER_STATUS = {"RES": "Reserve/IR", "INA": "Inactive"}
PRACTICE = {
    "Did Not Participate In Practice": "Did not practice",
    "Limited Participation in Practice": "Limited",
    "Full Participation in Practice": "Full",
}
NOTABLE_RZ_SHARE, NOTABLE_YARD_SHARE = 0.04, 0.05


def _offense_tds(pbp: pd.DataFrame) -> pd.DataFrame:
    """Offensive rushing/receiving TD plays (no 2-pt tries, no nullified plays)."""
    z = lambda c: pbp[c].fillna(0).astype(int)  # noqa: E731
    tds = pbp[
        (z("touchdown") == 1) & (pbp["td_team"] == pbp["posteam"]) & pbp["play_type"].isin(["run", "pass"])
        & (z("two_point_attempt") == 0) & (z("play_deleted") == 0)
    ].copy()
    tds["in_rz"] = tds["yardline_100"] <= 20
    return tds


def _long_tds_per_game(tds: pd.DataFrame, games: pd.DataFrame, key: str) -> pd.Series:
    """Outside-red-zone TDs per game for each team (offense if key=posteam, allowed if defteam)."""
    g = games.rename(columns={"team": key})[[key, "game_id"]]
    n_games = g.groupby(key).size()
    long_tds = tds[~tds["in_rz"]].merge(g, on=[key, "game_id"]).groupby(key).size()
    return long_tds.reindex(n_games.index, fill_value=0) / n_games


def _league_rates(season: int, through: int, off: pd.DataFrame, pw: pd.DataFrame) -> dict:
    """League-wide rates used as weights and as the averages things are pulled toward."""
    plays = redzone._plays(season, through, None, "offense")
    rz = redzone._rz_opportunities(plays, positions(season))
    rush, tar = rz[rz["is_rush"]], rz[rz["is_target"]]

    sched = db.query_df(
        "SELECT home_score, away_score FROM schedule WHERE season = ? AND game_type = 'REG' "
        "AND week <= ? AND home_score IS NOT NULL", [season, through])
    points = float(sched["home_score"].sum() + sched["away_score"].sum())

    scored = (pw["rushing_tds"].fillna(0) + pw["receiving_tds"].fillna(0)) > 0
    pos_rate = scored[pw["position"].isin(POSITIONS)].groupby(pw["position"]).mean()
    return {
        "rz_rush_td_rate": float(rush["rush_touchdown"].fillna(0).sum() / max(len(rush), 1)),
        "rz_target_td_rate": float(tar["pass_touchdown"].fillna(0).sum() / max(len(tar), 1)),
        "tds_per_point": len(_offense_tds(plays)) / points if points else None,
        "rz_td_pct": float(off["rz_td_drives"].sum() / max(off["rz_drives"].sum(), 1)),
        "pos_td_rate": {p: round(float(pos_rate.get(p, 0.0)), 4) for p in POSITIONS},
    }


def _position_factors(dfn_row: pd.Series, league: pd.DataFrame, rates: dict) -> dict:
    """How much more (or less) of its red zone scoring chances a defense gives each position vs the league."""
    def weighted(src, pos):
        return src[f"rz_att_{pos}"] * rates["rz_rush_td_rate"] + src[f"rz_tar_{pos}"] * rates["rz_target_td_rate"]

    opp_total = sum(weighted(dfn_row, p) for p in POSITIONS)
    lg = league[[f"rz_att_{p}" for p in POSITIONS] + [f"rz_tar_{p}" for p in POSITIONS]].sum()
    lg_total = sum(weighted(lg, p) for p in POSITIONS)
    factors = {}
    for p in POSITIONS:
        opp_share = weighted(dfn_row, p) / opp_total if opp_total else None
        lg_share = weighted(lg, p) / lg_total if lg_total else None
        raw = opp_share / lg_share if opp_share and lg_share else 1.0
        # Small samples swing a lot: pull halfway back toward neutral (1.0).
        factors[p] = float(1 + FACTOR_SHRINK * (raw - 1))
    return factors


def _usage(rows: pd.DataFrame) -> pd.DataFrame:
    """Per player: name, position, rushing+receiving yards and TDs, games played (from player-week rows)."""
    rows = rows.assign(
        yards=rows["rushing_yards"].fillna(0) + rows["receiving_yards"].fillna(0),
        tds=rows["rushing_tds"].fillna(0) + rows["receiving_tds"].fillna(0),
    ).sort_values("week")
    return rows.groupby("player_id").agg(
        player_name=("player_display_name", "last"), position=("position", "last"),
        yards=("yards", "sum"), tds=("tds", "sum"), games_played=("game_id", "nunique"))


def _regressed_td_pct(row: pd.Series, league_pct: float) -> float:
    return float((row["rz_td_drives"] + TD_PCT_PRIOR_DRIVES * league_pct) / (row["rz_drives"] + TD_PCT_PRIOR_DRIVES))


def _avg(a, b):
    vals = [v for v in (a, b) if v is not None and not pd.isna(v)]
    return float(np.mean(vals)) if vals else 0.0


def _availability(season: int, week: int, team: str) -> tuple[set | None, dict]:
    """(player_ids on the team's roster for the week or None if no roster data, {player_id: status info})."""
    roster_ids, info = None, {}
    if db.table_exists("rosters"):
        r = db.query_df(
            "SELECT gsis_id, status, week FROM rosters WHERE season = ? AND team = ? AND week = "
            "(SELECT max(week) FROM rosters WHERE season = ? AND team = ? AND week <= ?)",
            [season, team, season, team, week])
        if not r.empty:
            r = r[r["status"].isin(["ACT", *ROSTER_STATUS])]
            roster_ids = set(r["gsis_id"])
            this_week = int(r["week"].max()) == week
            for pid, st in zip(r["gsis_id"], r["status"]):
                # "Inactive" on an older roster only meant that game; reserve/IR carries over.
                if st == "RES" or (st == "INA" and this_week):
                    info[pid] = {"status": ROSTER_STATUS[st], "injury": None, "practice": None, "source": "Roster"}
    if db.table_exists("injuries"):
        inj = db.query_df(
            "SELECT gsis_id, report_status, report_primary_injury, practice_primary_injury, practice_status "
            "FROM injuries WHERE season = ? AND team = ? AND week = ?", [season, team, week])
        for r in inj.itertuples():
            injury = r.report_primary_injury if isinstance(r.report_primary_injury, str) else (
                r.practice_primary_injury if isinstance(r.practice_primary_injury, str) else None)
            practice = PRACTICE.get(r.practice_status, r.practice_status if isinstance(r.practice_status, str) else None)
            status = r.report_status if isinstance(r.report_status, str) else (
                "Did not practice" if practice == "Did not practice" else None)
            if r.gsis_id in info:  # roster status (reserve/inactive) wins; add injury details
                info[r.gsis_id].update(injury=injury, practice=practice)
            elif status:
                info[r.gsis_id] = {"status": status, "injury": injury, "practice": practice, "source": "Injury report"}
    return roster_ids, info


def _apply_sleeper(season: int, team: str, players: pd.DataFrame, info: dict) -> str | None:
    """Layer Sleeper's live status on top (game-day decisions the official report doesn't have yet).

    A player is out if *either* source says so. Matches on NFL player ID when Sleeper has it, otherwise on
    full name within the team, otherwise on last name + position (nicknames) if that's unique in the team.
    Returns when Sleeper's data was fetched (None if there's none).
    """
    if not db.table_exists("sleeper_status"):
        return None
    sl = db.query_df("SELECT * FROM sleeper_status WHERE season = ? AND team = ?", [season, team])
    if sl.empty:
        return None
    by_id = {g: r for g, r in zip(sl["gsis_id"], sl.to_dict("records")) if isinstance(g, str)}
    def unique(keys):  # map key -> row, skipping keys shared by two players (ambiguous)
        counts = pd.Series(keys).value_counts()
        return {k: r for k, r in zip(keys, sl.to_dict("records")) if k and counts[k] == 1}
    by_name = unique(list(sl["name_key"]))
    by_last = unique(list(zip(sl["position"], sl["last_key"])))  # nicknames: "Bam" vs "Zonovan" Knight
    for pid, name, pos in zip(players.index, players["player_name"], players["position"]):
        row = by_id.get(pid) or by_name.get(name_key(name)) or by_last.get((pos, last_name_key(name)))
        status = SLEEPER_STATUS.get(row["injury_status"]) if row else None
        if not status:
            continue
        current = info.get(pid)
        if status in UNAVAILABLE and (current is None or current["status"] not in UNAVAILABLE):
            info[pid] = {"status": status, "source": "Sleeper (live)",
                         "injury": row["injury_body_part"] or (current or {}).get("injury"),
                         "practice": (current or {}).get("practice")}
        elif current is None:  # Questionable per Sleeper, not on the official report
            info[pid] = {"status": status, "source": "Sleeper (live)", "injury": row["injury_body_part"], "practice": None}
    return str(sl["fetched_at"].max())[:16]


def game_td_outlook(season: int, week: int, sides: list[dict], last_n: int | None,
                    tables: tuple[pd.DataFrame, pd.DataFrame], top_n: int = 10) -> dict | None:
    """sides: [{"team", "opp", "implied_pts"}, ...] for the two teams in the game."""
    through = week - 1
    off, dfn = tables
    if through < 1 or off.empty:
        return None
    off_i, dfn_i = off.set_index("team"), dfn.set_index("team")

    pw = db.query_df(
        "SELECT player_id, player_display_name, position, team, game_id, week, rushing_yards, receiving_yards, "
        "rushing_tds, receiving_tds FROM player_week WHERE season = ? AND season_type = 'REG' AND week <= ?",
        [season, through])
    rates = _league_rates(season, through, off, pw)
    pos_lam = {p: -np.log(1 - min(r, 0.95)) for p, r in rates["pos_td_rate"].items()}

    games = team_games(season, through, last_n)
    pbp = db.query_df("SELECT * FROM pbp WHERE season = ? AND season_type = 'REG' AND week <= ?",
                      [season, through])
    tds = _offense_tds(pbp)
    long_off = _long_tds_per_game(tds, games, "posteam")
    long_def = _long_tds_per_game(tds, games, "defteam")

    live = week == matchups.current_week(season)[0]
    injuries_updated = None
    all_teams_rz = None  # every player's red zone usage across teams (only needed for traded players)
    teams_out, players_out, injuries_out = [], [], []
    for s in sides:
        team, opp = s["team"], s["opp"]
        if team not in off_i.index or opp not in dfn_i.index:
            continue
        o, d = off_i.loc[team], dfn_i.loc[opp]

        # 1. Team expected TDs
        td_pct = _avg(_regressed_td_pct(o, rates["rz_td_pct"]), _regressed_td_pct(d, rates["rz_td_pct"]))
        rz_tds = _avg(o["rz_drives_pg"], d["rz_drives_pg"]) * td_pct
        long_tds = _avg(long_off.get(team), long_def.get(opp))
        stats_tds = rz_tds + long_tds
        vegas = s.get("implied_pts") is not None and rates["tds_per_point"]
        team_tds = s["implied_pts"] * rates["tds_per_point"] if vegas else stats_tds
        scale = team_tds / stats_tds if stats_tds else 0.0
        rz_tds, long_tds = rz_tds * scale, long_tds * scale
        teams_out.append({"team": team, "exp_tds": round(team_tds, 2), "source": "vegas" if vegas else "stats",
                          "exp_rz_tds": round(rz_tds, 2), "exp_long_tds": round(long_tds, 2)})

        # 2. Candidates and who's available
        tgames = games[games["team"] == team]
        n_games = len(tgames)
        skill = pw["position"].isin(POSITIONS)
        tpw = pw[(pw["team"] == team) & pw["game_id"].isin(tgames["game_id"]) & skill]
        roster_ids, status_info = _availability(season, week, team)
        movers = set()
        if roster_ids is not None:
            tpw = tpw[tpw["player_id"].isin(roster_ids)]
            # Players who joined by trade/signing: on this roster now, with 2026 games for another team.
            movers = set(pw.loc[pw["player_id"].isin(roster_ids) & (pw["team"] != team) & skill, "player_id"])
        elif not tpw.empty:  # no roster data: players who played in the team's latest game
            tpw = tpw[tpw["player_id"].isin(set(tpw.loc[tpw["week"] == tpw["week"].max(), "player_id"]))]
        if tpw.empty and not movers:
            continue

        per = _usage(tpw)
        rzp = redzone.player_redzone(season, team, through, last_n).set_index("player_id")[["rz_att", "rz_tar"]]
        per = per.join(rzp, how="left")
        per["joined_from"] = None
        if movers:
            # Count a newcomer's games with every team, as per-game rates scaled to this team's games,
            # so he gets a fair share until he has a history here (his new role may differ).
            if all_teams_rz is None:
                all_teams_rz = (redzone.player_redzone(season, None, through, last_n)
                                .groupby("player_id")[["rz_att", "rz_tar"]].sum())
            rows = pw[pw["player_id"].isin(movers) & skill].sort_values("week")
            if last_n:
                rows = rows.groupby("player_id").tail(last_n)
            mv = _usage(rows).join(all_teams_rz, how="left")
            for col in ["yards", "rz_att", "rz_tar"]:
                mv[col] = mv[col].astype(float).fillna(0.0) / mv["games_played"] * n_games
            mv["joined_from"] = rows[rows["team"] != team].groupby("player_id")["team"].last()
            per = pd.concat([per.drop(index=list(movers), errors="ignore"), mv])
        per[["rz_att", "rz_tar"]] = per[["rz_att", "rz_tar"]].astype(float).fillna(0.0)  # none if no RZ plays
        if live:  # Sleeper only describes "now", so only use it for the current week
            injuries_updated = _apply_sleeper(season, team, per, status_info) or injuries_updated
        per["status"] = [status_info.get(pid, {}).get("status") for pid in per.index]
        per["available"] = ~per["status"].isin(UNAVAILABLE)

        factors = _position_factors(d, dfn, rates)
        per["rz_weight"] = ((per["rz_att"] * rates["rz_rush_td_rate"] + per["rz_tar"] * rates["rz_target_td_rate"])
                            * per["position"].map(factors).fillna(1.0))
        per["yards"] = per["yards"].clip(lower=0)

        def shares(mask):
            rz_total, yd_total = per.loc[mask, "rz_weight"].sum(), per.loc[mask, "yards"].sum()
            return (per["rz_weight"].where(mask, 0) / rz_total if rz_total else per["rz_weight"] * 0,
                    per["yards"].where(mask, 0) / yd_total if yd_total else per["yards"] * 0)

        usual_rz, usual_yd = shares(per.index == per.index)       # everyone, as if healthy
        per["rz_share"], per["yard_share"] = shares(per["available"])  # work redistributed to who's left

        # 3-4. Expected TDs, pulled toward the position average, and chance to score
        raw = rz_tds * per["rz_share"] + long_tds * per["yard_share"]
        per["exp_tds"] = np.where(per["available"],
                                  (1 - PLAYER_SHRINK) * raw + PLAYER_SHRINK * per["position"].map(pos_lam), 0.0)
        per["td_prob"] = 1 - np.exp(-per["exp_tds"])

        for pid, r in per.iterrows():
            info = status_info.get(pid, {})
            base = {"player_id": pid, "player_name": r["player_name"], "team": team, "opp": opp,
                    "position": r["position"], "status": info.get("status"), "injury": info.get("injury"),
                    "status_source": info.get("source"),
                    "joined_from": r["joined_from"] if isinstance(r["joined_from"], str) else None,
                    "tds": int(r["tds"])}
            if r["available"]:
                players_out.append({
                    **base,
                    "td_prob": round(float(r["td_prob"]), 3), "exp_tds": round(float(r["exp_tds"]), 3),
                    "rz_att_pg": round(float(r["rz_att"]) / n_games, 2),
                    "rz_tar_pg": round(float(r["rz_tar"]) / n_games, 2),
                    "rz_share": round(float(r["rz_share"]), 3), "yard_share": round(float(r["yard_share"]), 3),
                    "games": n_games, "matchup_factor": round(factors.get(r["position"], 1.0), 2),
                })
            if info and (usual_rz[pid] >= NOTABLE_RZ_SHARE or usual_yd[pid] >= NOTABLE_YARD_SHARE):
                injuries_out.append({
                    **base, "practice": info.get("practice"), "excluded": not r["available"],
                    "usual_rz_share": round(float(usual_rz[pid]), 3),
                    "usual_yard_share": round(float(usual_yd[pid]), 3),
                    "games_played": int(r["games_played"]), "games": n_games,
                })

    players_out.sort(key=lambda p: p["td_prob"], reverse=True)
    injuries_out.sort(key=lambda p: (not p["excluded"], -(p["usual_rz_share"] + p["usual_yard_share"])))
    return {
        "teams": teams_out,
        "players": [p for p in players_out if p["td_prob"] > 0][:top_n],
        "injuries": injuries_out,
        "injuries_updated": injuries_updated,  # when Sleeper's live statuses were fetched (current week only)
        "league": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in rates.items()},
    }
