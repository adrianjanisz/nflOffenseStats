"""Weekly matchup view: an offense's red zone usage vs its opponent defense's red zone/fantasy points allowed.

All stats come from games *before* the selected week, so the view works as a preview of that week.

Matchup score (0-100): weighted average of percentiles; higher = better for the offense's players at that
position. Weights follow a backtest of 2026 weeks 3-8: Vegas and what the offense itself produces predicted
weekly fantasy points best; what a defense "allows" was much weaker (and is opponent-adjusted here).
Team stats are ranked against all 32 teams, and the implied total against every implied total this season,
so a score means the same thing whichever games are on the slate.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .. import config, db
from . import fpa, redzone
from .common import rank_desc

SCORE_WEIGHTS = {
    "implied_pts": 0.35,               # Vegas implied team total
    "team_pos_fp_pg": 0.30,            # fantasy points the offense's own players score at the position
    "team_pos_rz_opps_pg": 0.15,       # red zone usage the offense gives the position
    "opp_fpa_adj_pg": 0.10,            # defense's fantasy points allowed to the position, opponent-adjusted
    "opp_rz_drives_allowed_pg": 0.10,  # red zone drives the defense allows
}
SCORE_COMPONENTS = list(SCORE_WEIGHTS)


def schedule(season: int, week: int | None = None) -> pd.DataFrame:
    if not db.table_exists("schedule"):
        return pd.DataFrame()
    sql = "SELECT * FROM schedule WHERE season = ? AND game_type = 'REG'"
    params: list = [season]
    if week is not None:
        sql += " AND week = ?"
        params.append(week)
    return db.query_df(sql + " ORDER BY week, gameday, gametime", params)


def next_week(season: int) -> int:
    """First regular-season week that still has unplayed games."""
    s = schedule(season)
    if s.empty:
        return 1
    unplayed = s[s["home_score"].isna()]
    return int(unplayed["week"].min()) if not unplayed.empty else int(s["week"].max())


def _next_tuesday_after(d: date) -> date:
    return d + timedelta(days=(1 - d.weekday()) % 7 or 7)  # weekday(): Monday 0, Tuesday 1


def _week_rollovers(season: int) -> list[tuple[int, date | None]] | None:
    """[(week, date the following week opens)], or None if the schedule has no game dates.

    A week stays open through the Monday after its last game; the next week opens on Tuesday
    (or on its first game day, if a game comes before that Tuesday).
    """
    s = schedule(season)
    if s.empty or s["gameday"].isna().any():
        return None
    days = s.groupby("week")["gameday"].agg(["min", "max"]).sort_index()
    weeks = [int(w) for w in days.index]
    out = []
    for i, w in enumerate(weeks):
        opens = _next_tuesday_after(date.fromisoformat(str(days.at[w, "max"])[:10]))
        if i + 1 < len(weeks):
            opens = min(opens, date.fromisoformat(str(days.at[weeks[i + 1], "min"])[:10]))
            out.append((w, opens))
        else:
            out.append((w, None))  # last week of the season
    return out


def current_week(season: int, today: date | None = None) -> tuple[int, date | None]:
    """The one week the app lets you pick, and the date the following week opens (None if none).

    This keeps the app on the week that has Vegas lines; later weeks don't have them yet.
    """
    today = today or datetime.now(ZoneInfo(config.TIMEZONE)).date()
    rollovers = _week_rollovers(season)
    if rollovers is None:  # no game dates: first week that still has unplayed games
        return next_week(season), None
    for week, opens in rollovers:
        if opens is None or today < opens:
            return week, opens
    return rollovers[-1][0], None


def _pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True)


def _implied(total, spread, home: bool):
    """Vegas implied points. spread_line > 0 means the home team is favored."""
    if pd.isna(total) or pd.isna(spread):
        return None
    return (total + spread) / 2 if home else (total - spread) / 2


def _implied_percentile(season: int, values: pd.Series) -> pd.Series:
    """Percentile of each implied total among every implied total this season (both teams, all weeks)."""
    s = schedule(season).dropna(subset=["total_line", "spread_line"])
    ref = np.sort(np.concatenate([((s["total_line"] + s["spread_line"]) / 2).to_numpy(),
                                  ((s["total_line"] - s["spread_line"]) / 2).to_numpy()]))
    v = pd.to_numeric(values, errors="coerce")
    if not len(ref):
        return pd.Series(np.nan, index=values.index)
    # midpoint of "share below" and "share at or below", same convention as rank(pct=True)
    pct = (np.searchsorted(ref, v.fillna(0), "left") + np.searchsorted(ref, v.fillna(0), "right")) / 2 / len(ref)
    return pd.Series(np.where(v.isna(), np.nan, pct), index=values.index)


def redzone_tables(season: int, week: int, last_n: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Offense and defense red zone tables from games before `week` (empty before week 2)."""
    if week - 1 < 1:
        return pd.DataFrame(), pd.DataFrame()
    return (redzone.team_redzone(season, "offense", week - 1, last_n),
            redzone.team_redzone(season, "defense", week - 1, last_n))


def matchups(season: int, week: int, pos: str, last_n: int | None = None, recent_n: int = 4,
             tables: tuple[pd.DataFrame, pd.DataFrame] | None = None) -> list[dict]:
    """`tables` (from redzone_tables) can be passed in to avoid recomputing them per position."""
    games = schedule(season, week)
    if games.empty:
        return []
    through = week - 1

    rows = []
    for _, g in games.iterrows():
        total, spread = g["total_line"], g["spread_line"]  # spread_line > 0 means home favored
        for team, opp, home in ((g["home_team"], g["away_team"], True), (g["away_team"], g["home_team"], False)):
            implied = _implied(total, spread, home)
            rows.append({
                "game_id": g["game_id"], "gameday": g["gameday"], "gametime": g["gametime"],
                "team": team, "opp": opp, "home": home,
                "team_score": g["home_score"] if home else g["away_score"],
                "opp_score": g["away_score"] if home else g["home_score"],
                "spread": (-spread if home else spread) if pd.notna(spread) else None,
                "implied_pts": round(implied, 1) if implied is not None else None,
            })
    out = pd.DataFrame(rows)

    if through >= 1:
        off, dfn = tables if tables is not None else redzone_tables(season, week, last_n)
        if not off.empty:
            off_t = pd.DataFrame({
                "team": off["team"],
                "team_rz_drives_pg": off["rz_drives_pg"],
                "team_rz_td_pct": off["rz_td_pct"],
                "team_pos_rz_opps_pg": redzone.position_rz_opps(off, pos).round(2),
            })
            def_t = pd.DataFrame({
                "opp": dfn["team"],
                "opp_rz_drives_allowed_pg": dfn["rz_drives_pg"],
                "opp_rz_td_pct_allowed": dfn["rz_td_pct"],
                "opp_pos_rz_opps_allowed_pg": redzone.position_rz_opps(dfn, pos).round(2),
            })
            out = out.merge(off_t, on="team", how="left").merge(def_t, on="opp", how="left")

        f = fpa.fpa_summary(season, pos, through, recent_n)
        if not f.empty:
            out = out.merge(
                f[["team", "fpa_pg", "fpa_rank", "fpa_recent_pg", "fpa_recent_rank"]]
                .rename(columns=lambda c: "opp" if c == "team" else f"opp_{c}"),
                on="opp", how="left")

        prod = fpa.position_production(season, pos, through).set_index("team")
        if not prod.empty:
            out["team_pos_fp_pg"] = out["team"].map(prod["off_fp_pg"])
            out["opp_fpa_adj_pg"] = out["opp"].map(prod["def_fpa_adj_pg"])
            out["opp_fpa_adj_rank"] = out["opp"].map(rank_desc(prod["def_fpa_adj_pg"]))

        # Percentiles: team stats vs all 32 teams; the implied total vs every implied total this season.
        pct = pd.DataFrame(index=out.index)
        lookups = {}
        if not prod.empty:
            lookups["team_pos_fp_pg"] = (prod["off_fp_pg"], "team")
            lookups["opp_fpa_adj_pg"] = (prod["def_fpa_adj_pg"], "opp")
        if not off.empty:
            lookups["team_pos_rz_opps_pg"] = (redzone.position_rz_opps(off.set_index("team"), pos), "team")
            lookups["opp_rz_drives_allowed_pg"] = (dfn.set_index("team")["rz_drives_pg"], "opp")
        for name, (series, side) in lookups.items():
            pct[name] = out[side].map(_pct(series))
        pct["implied_pts"] = _implied_percentile(season, out["implied_pts"])
        pct = pct[[c for c in SCORE_COMPONENTS if c in pct]]
        weights = pd.Series(SCORE_WEIGHTS)[pct.columns]
        total_w = pct.notna().mul(weights, axis=1).sum(axis=1)
        score = pct.fillna(0).mul(weights, axis=1).sum(axis=1) / total_w.where(total_w > 0)
        out["score"] = (score * 100).round(1)
        out["score_parts"] = [
            {k: (None if pd.isna(v) else round(float(v) * 100, 1)) for k, v in r.items()}
            for r in pct.to_dict("records")
        ]

    yahoo = fpa.yahoo_fpa(season, pos, "average")
    if not yahoo.empty:
        out = out.merge(yahoo[["team", "rank", "pts_against"]]
                        .rename(columns={"team": "opp", "rank": "opp_yahoo_rank",
                                         "pts_against": "opp_yahoo_pts_against"}),
                        on="opp", how="left")

    if "score" in out:
        out = out.sort_values("score", ascending=False, na_position="last")
    return out.replace({np.nan: None}).to_dict("records")


def grid(season: int, week: int, last_n: int | None = None) -> list[dict]:
    """One row per team playing this week with its matchup score (and parts) at every position."""
    tables = redzone_tables(season, week, last_n)
    by_team: dict[str, dict] = {}
    for pos in ["QB", "RB", "WR", "TE"]:
        for r in matchups(season, week, pos, last_n, tables=tables):
            row = by_team.setdefault(r["team"], {
                k: r.get(k) for k in ("game_id", "gameday", "gametime", "team", "opp", "home",
                                      "team_score", "opp_score", "implied_pts", "spread")})
            row[pos] = r.get("score")
            row[f"{pos}_parts"] = r.get("score_parts")
    # Game order (kickoff), away team first within a game
    return sorted(by_team.values(), key=lambda r: (str(r["gameday"]), str(r["gametime"]), r["game_id"], r["home"]))
