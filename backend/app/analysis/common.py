"""Shared helpers: game windows and player positions."""
import pandas as pd

from .. import db


def latest_week(season: int) -> int:
    """Last regular-season week with play-by-play data (0 if none)."""
    if not db.table_exists("pbp"):
        return 0
    v = db.cursor().execute(
        "SELECT max(week) FROM pbp WHERE season = ? AND season_type = 'REG'", [season]
    ).fetchone()[0]
    return int(v or 0)


def team_games(season: int, through_week: int | None = None, last_n: int | None = None) -> pd.DataFrame:
    """(team, game_id, week) for each team's games, limited to `through_week` and each team's last N games.

    Using each team's last N *games* (not calendar weeks) keeps bye weeks from skewing windows.
    """
    if not db.table_exists("pbp"):
        return pd.DataFrame(columns=["team", "game_id", "week"])
    tw = through_week if through_week is not None else 99
    df = db.query_df(
        """
        SELECT team, game_id, week FROM (
            SELECT team, game_id, week,
                   row_number() OVER (PARTITION BY team ORDER BY week DESC) AS rn
            FROM (SELECT DISTINCT posteam AS team, game_id, week FROM pbp
                  WHERE season = ? AND season_type = 'REG' AND week <= ? AND posteam IS NOT NULL)
        ) WHERE rn <= ?
        """,
        [season, tw, last_n or 99],
    )
    return df


def positions(season: int) -> pd.Series:
    """player_id -> position (most recent listed this season)."""
    if not db.table_exists("player_week"):
        return pd.Series(dtype=str)
    df = db.query_df(
        "SELECT player_id, arg_max(position, week) AS position FROM player_week "
        "WHERE season = ? GROUP BY player_id",
        [season],
    )
    return df.set_index("player_id")["position"]


def rank_desc(s: pd.Series) -> pd.Series:
    """Rank 1 = highest value (Yahoo convention: 1 gives up the most)."""
    return s.rank(ascending=False, method="min").astype("Int64")
