"""Weekly fantasy points allowed (FPA) by position, computed from nflverse player stats."""
import json

import numpy as np
import pandas as pd

from .. import config, db
from .common import rank_desc, team_games


def fantasy_points(df: pd.DataFrame, scoring: dict = config.SCORING) -> pd.Series:
    s = scoring
    z = lambda c: df[c].fillna(0)  # noqa: E731
    return (
        z("passing_yards") * s["passing_yards"]
        + z("passing_tds") * s["passing_tds"]
        + z("passing_interceptions") * s["passing_interceptions"]
        + z("rushing_yards") * s["rushing_yards"]
        + z("rushing_tds") * s["rushing_tds"]
        + z("receptions") * s["receptions"]
        + z("receiving_yards") * s["receiving_yards"]
        + z("receiving_tds") * s["receiving_tds"]
        + z("special_teams_tds") * s["special_teams_tds"]
        + (z("passing_2pt_conversions") + z("rushing_2pt_conversions") + z("receiving_2pt_conversions")) * s["two_pt"]
        + (z("sack_fumbles_lost") + z("rushing_fumbles_lost") + z("receiving_fumbles_lost")) * s["fumbles_lost"]
    )


def weekly_fpa(season: int, pos: str, through_week: int | None = None) -> pd.DataFrame:
    """One row per (defense team, game): fantasy points allowed to `pos`. Games with nothing allowed count as 0."""
    games = team_games(season, through_week)  # defense plays in the same games it possesses in
    if games.empty or not db.table_exists("player_week"):
        return pd.DataFrame(columns=["team", "game_id", "week", "fpa"])
    pw = db.query_df(
        "SELECT * FROM player_week WHERE season = ? AND season_type = 'REG' AND position = ?",
        [season, pos],
    )
    pw["pts"] = fantasy_points(pw)
    allowed = (pw.groupby(["opponent_team", "game_id"])["pts"].sum()
               .rename("fpa").reset_index().rename(columns={"opponent_team": "team"}))
    out = games.merge(allowed, on=["team", "game_id"], how="left").fillna({"fpa": 0.0})
    out["fpa"] = out["fpa"].round(2)
    return out.sort_values(["team", "week"]).reset_index(drop=True)


def fpa_summary(season: int, pos: str, through_week: int | None = None, last_n: int = 4) -> pd.DataFrame:
    """Per defense: season average, last-N-games average, ranks (1 = allows the most), weekly values."""
    wk = weekly_fpa(season, pos, through_week)
    if wk.empty:
        return pd.DataFrame()
    recent = wk.sort_values("week").groupby("team").tail(last_n)
    out = pd.DataFrame({
        "games": wk.groupby("team").size(),
        "fpa_pg": wk.groupby("team")["fpa"].mean().round(2),
        "fpa_recent_pg": recent.groupby("team")["fpa"].mean().round(2),
    })
    out["fpa_rank"] = rank_desc(out["fpa_pg"])
    out["fpa_recent_rank"] = rank_desc(out["fpa_recent_pg"])
    out["weekly"] = wk.groupby("team").apply(
        lambda d: [{"week": int(w), "fpa": float(f)} for w, f in zip(d["week"], d["fpa"])],
        include_groups=False)
    return out.reset_index().sort_values("fpa_rank").reset_index(drop=True)


def yahoo_fpa(season: int, pos: str, mode: str = "average") -> pd.DataFrame:
    if not db.table_exists("yahoo_fpa"):
        return pd.DataFrame()
    df = db.query_df(
        "SELECT team, rank, pts_against, stats, fetched_at FROM yahoo_fpa "
        "WHERE season = ? AND pos = ? AND mode = ? ORDER BY rank",
        [season, pos, mode],
    )
    df["stats"] = df["stats"].map(lambda s: json.loads(s) if isinstance(s, str) else s)
    return df


def position_production(season: int, pos: str, through_week: int | None = None) -> pd.DataFrame:
    """Per team, at one position (half-PPR, games through `through_week`):

    - off_fp_pg:      fantasy points the team's own players score per game
    - def_fpa_pg:     fantasy points the team's defense allows per game (raw)
    - def_fpa_adj_pg: the same, adjusted for the offenses faced. Each game is compared with what that
                      offense usually scores at the position in its *other* games, so a defense isn't
                      punished for facing good offenses (or flattered by facing bad ones).
    """
    wk = weekly_fpa(season, pos, through_week)
    if wk.empty:
        return pd.DataFrame(columns=["team", "off_fp_pg", "def_fpa_pg", "def_fpa_adj_pg"])
    games = team_games(season, through_week)
    pairs = games.merge(games, on="game_id", suffixes=("", "_off"))
    pairs = pairs.loc[pairs["team"] != pairs["team_off"], ["team", "game_id", "team_off"]]
    wk = wk.merge(pairs, on=["team", "game_id"]).rename(columns={"team_off": "off"})
    # The points a defense allows to a position in a game are the points that offense scored there.
    league = wk["fpa"].mean()
    total = wk.groupby("off")["fpa"].agg(["sum", "count"])
    s, n = wk["off"].map(total["sum"]), wk["off"].map(total["count"])
    wk["expected"] = np.where(n > 1, (s - wk["fpa"]) / (n - 1).where(n > 1, 1), league)
    out = pd.DataFrame({
        "off_fp_pg": wk.groupby("off")["fpa"].mean(),
        "def_fpa_pg": wk.groupby("team")["fpa"].mean(),
        "def_fpa_adj_pg": league + (wk["fpa"] - wk["expected"]).groupby(wk["team"]).mean(),
    }).round(2)
    return out.rename_axis("team").reset_index()
