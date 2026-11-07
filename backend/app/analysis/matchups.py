"""Weekly matchup view: an offense's red zone usage vs its opponent defense's red zone/fantasy points allowed.

All stats come from games *before* the selected week, so the view works as a preview of that week.

Matchup score (0-100): average league percentile of the components below; higher = better for the offense's
players at that position. It is intentionally simple and transparent; see `SCORE_COMPONENTS`.
"""
import numpy as np
import pandas as pd

from .. import db
from . import fpa, redzone

SCORE_COMPONENTS = [
    "opp_fpa_pg",                  # defense's season fantasy points allowed to the position
    "opp_fpa_recent_pg",           # same, last N games
    "opp_pos_rz_opps_allowed_pg",  # red zone opportunities the defense allows to the position
    "opp_rz_drives_allowed_pg",    # red zone drives the defense allows
    "team_pos_rz_opps_pg",         # red zone opportunities the offense gives the position
    "team_rz_drives_pg",           # red zone drives the offense creates
    "implied_pts",                 # Vegas implied team total (when available)
]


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


def _pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True)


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
            implied = None
            if pd.notna(total) and pd.notna(spread):
                implied = (total + spread) / 2 if home else (total - spread) / 2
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

        # League-wide percentiles (all 32 teams, not only this week's slate) for the score.
        pct = pd.DataFrame(index=out.index)
        lookups = {
            "opp_fpa_pg": (f, "team", "fpa_pg", "opp"),
            "opp_fpa_recent_pg": (f, "team", "fpa_recent_pg", "opp"),
        }
        if not off.empty:
            lookups.update({
                "opp_pos_rz_opps_allowed_pg": (dfn.assign(v=redzone.position_rz_opps(dfn, pos)), "team", "v", "opp"),
                "opp_rz_drives_allowed_pg": (dfn, "team", "rz_drives_pg", "opp"),
                "team_pos_rz_opps_pg": (off.assign(v=redzone.position_rz_opps(off, pos)), "team", "v", "team"),
                "team_rz_drives_pg": (off, "team", "rz_drives_pg", "team"),
            })
        for name, (src, key, col, side) in lookups.items():
            if src is None or src.empty:
                continue
            pct[name] = out[side].map(src.set_index(key)[col].pipe(_pct))
        if out["implied_pts"].notna().any():
            pct["implied_pts"] = _pct(out["implied_pts"].astype(float))
        if not pct.empty:
            out["score"] = (pct.mean(axis=1, skipna=True) * 100).round(1)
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
