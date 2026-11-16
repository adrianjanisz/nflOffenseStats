"""Sleeper's free public API: live injury status (updated through game day, incl. inactives).

https://docs.sleeper.com/ : no key needed, free for non-commercial use. Sleeper asks that the players
endpoint be called at most once per day, so scheduled refreshes respect that and extra calls only happen
when you click "Update injuries" (with a cooldown); see app/ingest/run_all.py.
"""
import httpx
import pandas as pd

from .. import config
from ..teams import TEAMS, last_name_key, name_key

URL = "https://api.sleeper.app/v1/players/nfl"
POSITIONS = ["QB", "RB", "WR", "TE"]
TEAM_MAP = {"LAR": "LA"}  # Sleeper abbreviation -> nflverse
COLUMNS = ["season", "fetched_at", "sleeper_id", "gsis_id", "full_name", "name_key", "last_key", "team", "position",
           "injury_status", "injury_body_part", "practice_participation", "roster_status",
           "depth_chart_position", "depth_chart_order"]


def parse(players: dict, season: int, fetched_at: pd.Timestamp) -> pd.DataFrame:
    rows = []
    for sid, p in players.items():
        team = TEAM_MAP.get(p.get("team"), p.get("team"))
        if p.get("position") not in POSITIONS or team not in TEAMS:
            continue
        rows.append({
            "season": season, "fetched_at": fetched_at, "sleeper_id": str(sid),
            "gsis_id": (p.get("gsis_id") or "").strip() or None,
            "full_name": p.get("full_name"), "name_key": name_key(p.get("full_name")),
            "last_key": name_key(p.get("last_name")) or last_name_key(p.get("full_name")),
            "team": team, "position": p.get("position"),
            "injury_status": p.get("injury_status"), "injury_body_part": p.get("injury_body_part"),
            "practice_participation": p.get("practice_participation"), "roster_status": p.get("status"),
            "depth_chart_position": p.get("depth_chart_position"), "depth_chart_order": p.get("depth_chart_order"),
        })
    return pd.DataFrame(rows, columns=COLUMNS)


def fetch_statuses(season: int) -> pd.DataFrame:
    """Active QB/RB/WR/TE (one filtered call per position: ~4 MB in total instead of ~15 MB)."""
    players = {}
    with httpx.Client(timeout=60, headers={"User-Agent": config.HTTP_USER_AGENT}) as client:
        for pos in POSITIONS:
            r = client.get(URL, params={"position": pos, "active": "true"})
            r.raise_for_status()
            players.update(r.json())
    df = parse(players, season, pd.Timestamp.now())
    if df["team"].nunique() != 32:
        raise ValueError(f"sleeper: expected players from 32 teams, found {df['team'].nunique()}")
    return df
