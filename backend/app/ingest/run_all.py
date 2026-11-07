"""Ingest jobs: download -> validate -> store in DuckDB. Safe to re-run.

CLI:  python -m app.ingest.run_all --season 2026 [--only pbp,player_week,schedule,yahoo]
"""
import argparse
import json
import logging
import threading
from datetime import datetime

import pandas as pd

from .. import config, db
from ..sources import nflverse, yahoo

log = logging.getLogger("ingest")
_running = threading.Lock()


def _check_teams(df: pd.DataFrame, col: str, name: str) -> None:
    n = df[col].dropna().nunique()
    if len(df) and n != 32:
        raise ValueError(f"{name}: expected 32 teams in '{col}', found {n}")


def job_pbp(season: int) -> int:
    df = nflverse.fetch_pbp(season)
    _check_teams(df, "posteam", "pbp")
    return db.replace_season("pbp", season, df)


def job_player_week(season: int) -> int:
    df = nflverse.fetch_player_week(season)
    return db.replace_season("player_week", season, df)


def job_schedule(season: int) -> int:
    df = nflverse.fetch_schedule(season)
    _check_teams(df, "home_team", "schedule")
    return db.replace_season("schedule", season, df)


def job_injuries(season: int) -> int:
    return db.replace_season("injuries", season, nflverse.fetch_injuries(season))


def job_rosters(season: int) -> int:
    df = nflverse.fetch_rosters(season)
    _check_teams(df, "team", "rosters")
    return db.replace_season("rosters", season, df)


def job_yahoo(season: int) -> int:
    rows = yahoo.fetch_all(season)
    df = pd.DataFrame([
        {**{k: r[k] for k in ("season", "pos", "mode", "team", "rank", "pts_against")},
         "stats": json.dumps(r["stats"]), "fetched_at": datetime.now()}
        for r in rows
    ])
    return db.replace_season("yahoo_fpa", season, df)


JOBS = {
    "schedule": job_schedule,
    "pbp": job_pbp,
    "player_week": job_player_week,
    "injuries": job_injuries,
    "rosters": job_rosters,
    "yahoo": job_yahoo,
}


def run(season: int, only: list[str] | None = None) -> list[dict]:
    """Run each job independently; one failing source never blocks the others."""
    if not _running.acquire(blocking=False):
        return [{"source": "all", "status": "skipped", "error": "ingest already running"}]
    results = []
    try:
        for name, fn in JOBS.items():
            if only and name not in only:
                continue
            started = datetime.now()
            status, rows, error = "success", 0, None
            try:
                rows = fn(season)
            except Exception as e:  # noqa: BLE001 - record any failure and continue
                status, error = "error", f"{type(e).__name__}: {e}"
                log.exception("ingest %s failed", name)
            finished = datetime.now()
            db.cursor().execute(
                "INSERT INTO ingest_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
                [name, season, started, finished, status, rows, error],
            )
            results.append({"source": name, "status": status, "rows": rows, "error": error})
            log.info("ingest %s: %s (%s rows)", name, status, rows)
    finally:
        _running.release()
    return results


def is_running() -> bool:
    return _running.locked()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--season", type=int, default=config.DEFAULT_SEASON)
    p.add_argument("--only", help="comma-separated: " + ",".join(JOBS))
    a = p.parse_args()
    results = run(a.season, a.only.split(",") if a.only else None)
    for r in results:
        print(f"{r['source']:12} {r['status']:8} rows={r.get('rows', 0)} {r.get('error') or ''}")
    if any(r["status"] == "error" for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
