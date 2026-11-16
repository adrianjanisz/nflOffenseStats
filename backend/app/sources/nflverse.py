"""Download nflverse release files (free, open data: https://github.com/nflverse/nflverse-data)."""
from pathlib import Path

import httpx
import pandas as pd

from .. import config

PBP_COLUMNS = [
    "game_id", "season", "season_type", "week", "posteam", "defteam", "home_team", "away_team",
    "fixed_drive", "fixed_drive_result", "drive_inside20", "yardline_100", "play_type",
    "rush_attempt", "pass_attempt", "sack", "qb_kneel", "qb_spike", "qb_scramble",
    "two_point_attempt", "play_deleted", "aborted_play",
    "rusher_player_id", "rusher_player_name", "receiver_player_id", "receiver_player_name",
    "passer_player_id", "passer_player_name",
    "touchdown", "rush_touchdown", "pass_touchdown", "td_team", "complete_pass",
    "epa",  # expected points added: team offense/defense efficiency (Moneyline view)
    # Player Props view: where passes and runs go, and whether plays succeed
    "pass_location", "air_yards", "run_location", "run_gap", "success", "yards_gained",
]

PLAYER_WEEK_COLUMNS = [
    "player_id", "player_display_name", "position", "season", "week", "season_type", "game_id",
    "team", "opponent_team",
    "completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions",
    "sack_fumbles_lost", "passing_2pt_conversions",
    "carries", "rushing_yards", "rushing_tds", "rushing_fumbles_lost", "rushing_2pt_conversions",
    "receptions", "targets", "receiving_yards", "receiving_tds", "receiving_fumbles_lost",
    "receiving_2pt_conversions", "special_teams_tds",
]

SCHEDULE_COLUMNS = [
    "game_id", "season", "game_type", "week", "gameday", "weekday", "gametime",
    "away_team", "away_score", "home_team", "home_score", "spread_line", "total_line",
    "away_moneyline", "home_moneyline", "away_rest", "home_rest",
    "roof", "stadium",
]


INJURY_COLUMNS = [
    "season", "game_type", "team", "week", "gsis_id", "position", "full_name",
    "report_primary_injury", "report_status", "practice_primary_injury", "practice_status",
]

ROSTER_COLUMNS = [
    "season", "week", "game_type", "team", "gsis_id", "full_name", "position", "status", "status_description_abbr",
]


def _download(url: str, dest: Path) -> Path:
    """Stream to a temp file then rename, so a failed download never replaces a good file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120,
                      headers={"User-Agent": config.HTTP_USER_AGENT}) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)
    tmp.replace(dest)
    return dest


def _require(df: pd.DataFrame, cols: list[str], name: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{name}: missing expected columns {missing}")


def fetch_pbp(season: int) -> pd.DataFrame:
    path = _download(f"{config.NFLVERSE_BASE}/pbp/play_by_play_{season}.parquet",
                     config.RAW_DIR / "pbp" / f"{season}.parquet")
    df = pd.read_parquet(path)
    _require(df, PBP_COLUMNS, "pbp")
    return df[PBP_COLUMNS]


def fetch_player_week(season: int) -> pd.DataFrame:
    path = _download(f"{config.NFLVERSE_BASE}/stats_player/stats_player_week_{season}.parquet",
                     config.RAW_DIR / "player_week" / f"{season}.parquet")
    df = pd.read_parquet(path)
    _require(df, PLAYER_WEEK_COLUMNS, "player_week")
    return df[PLAYER_WEEK_COLUMNS]


def fetch_schedule(season: int) -> pd.DataFrame:
    path = _download(f"{config.NFLVERSE_BASE}/schedules/games.csv",
                     config.RAW_DIR / "schedule" / "games.csv")
    df = pd.read_csv(path)
    _require(df, SCHEDULE_COLUMNS, "schedule")
    return df.loc[df["season"] == season, SCHEDULE_COLUMNS]


def fetch_injuries(season: int) -> pd.DataFrame:
    """Official weekly injury reports (practice participation + game status)."""
    path = _download(f"{config.NFLVERSE_BASE}/injuries/injuries_{season}.parquet",
                     config.RAW_DIR / "injuries" / f"{season}.parquet")
    df = pd.read_parquet(path)
    _require(df, INJURY_COLUMNS, "injuries")
    return df[INJURY_COLUMNS]


def fetch_rosters(season: int) -> pd.DataFrame:
    """Weekly rosters with each player's status (active, reserve/IR, inactive, ...)."""
    path = _download(f"{config.NFLVERSE_BASE}/weekly_rosters/roster_weekly_{season}.parquet",
                     config.RAW_DIR / "rosters" / f"{season}.parquet")
    df = pd.read_parquet(path)
    _require(df, ROSTER_COLUMNS, "rosters")
    return df[ROSTER_COLUMNS]
