"""App-wide settings. Override with environment variables."""
import os
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("NFL_DATA_DIR", BACKEND_DIR / "data"))
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "nfl.duckdb"

TIMEZONE = "America/New_York"
# Refresh automatically when the API starts and the data is more than 12 hours old (NFL_STARTUP_REFRESH=0 turns it off).
STARTUP_REFRESH = os.environ.get("NFL_STARTUP_REFRESH", "1") == "1"

NFLVERSE_BASE = "https://github.com/nflverse/nflverse-data/releases/download"
YAHOO_URL = "https://football.fantasysports.yahoo.com/f1/pointsagainst"
HTTP_USER_AGENT = "Mozilla/5.0 (compatible; nflOffenseStats/0.1; personal research)"

FANTASY_POSITIONS = ["QB", "RB", "WR", "TE"]
YAHOO_POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"]

# Yahoo default (half-PPR) scoring. Verified against Yahoo's points-against numbers.
SCORING = {
    "passing_yards": 0.04,
    "passing_tds": 4,
    "passing_interceptions": -1,
    "rushing_yards": 0.1,
    "rushing_tds": 6,
    "receptions": 0.5,
    "receiving_yards": 0.1,
    "receiving_tds": 6,
    "special_teams_tds": 6,
    "two_pt": 2,
    "fumbles_lost": -2,
}


def current_season(today: date | None = None) -> int:
    """NFL season year: games in Jan/Feb belong to the previous year's season."""
    today = today or date.today()
    return today.year if today.month >= 3 else today.year - 1


DEFAULT_SEASON = int(os.environ.get("NFL_SEASON", current_season()))
