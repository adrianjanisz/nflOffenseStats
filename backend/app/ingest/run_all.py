"""Ingest jobs: download -> validate -> store in DuckDB. Safe to re-run.

CLI:  python -m app.ingest.run_all --season 2026 [--only pbp,player_week,schedule,yahoo]
"""
import argparse
import json
import logging
import threading
from datetime import datetime, timedelta

import pandas as pd

from .. import config, db
from ..sources import nflverse, sleeper, yahoo

log = logging.getLogger("ingest")
_running = threading.Lock()
_pending = threading.Event()  # a background refresh was started but hasn't taken the lock yet

# The app refreshes itself on startup when the data is older than this (no schedule: it isn't always running).
STALE_AFTER = timedelta(hours=12)
CORE_SOURCES = ["schedule", "pbp", "player_week", "injuries", "rosters"]


# Sleeper asks that its players endpoint be called at most once a day. Automatic refreshes (on startup)
# respect that; clicking "Update injuries" can fetch again (for game-day inactives) but not more than every
# 10 minutes.
SLEEPER_SCHEDULED_EVERY = timedelta(hours=20)
SLEEPER_MANUAL_EVERY = timedelta(minutes=10)


class Skipped(Exception):
    """A job chose not to run (e.g. too soon since its last fetch)."""


def _last_success(source: str, season: int):
    v = db.cursor().execute(
        "SELECT max(finished_at) FROM ingest_runs WHERE source = ? AND season = ? AND status = 'success'",
        [source, season]).fetchone()[0]
    return v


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


def job_sleeper(season: int, manual: bool = False) -> int:
    last = _last_success("sleeper", season)
    wait = SLEEPER_MANUAL_EVERY if manual else SLEEPER_SCHEDULED_EVERY
    if last is not None and datetime.now() - last < wait:
        raise Skipped(f"last fetched {last:%H:%M}; Sleeper asks for infrequent calls (next allowed after "
                      f"{(last + wait):%a %H:%M})")
    return db.replace_season("sleeper_status", season, sleeper.fetch_statuses(season))


JOBS = {
    "schedule": job_schedule,
    "pbp": job_pbp,
    "player_week": job_player_week,
    "injuries": job_injuries,
    "rosters": job_rosters,
    "sleeper": job_sleeper,
    "yahoo": job_yahoo,
}


def run(season: int, only: list[str] | None = None, manual: bool = False) -> list[dict]:
    """Run each job independently; one failing source never blocks the others.

    manual=True when a person asked for it (the app's buttons), which lets Sleeper fetch more often;
    the automatic startup refresh runs with manual=False.
    """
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
                rows = fn(season, manual) if name == "sleeper" else fn(season)
            except Skipped as e:
                status, error = "skipped", str(e)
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
    return _running.locked() or _pending.is_set()


def last_full_refresh(season: int):
    """When every core nflverse source last refreshed successfully (the oldest of them), or None if never."""
    times = [_last_success(name, season) for name in CORE_SOURCES]
    return None if any(t is None for t in times) else min(times)


def needs_refresh(season: int, now: datetime | None = None) -> bool:
    last = last_full_refresh(season)
    return last is None or (now or datetime.now()) - last > STALE_AFTER


def start_background(season: int) -> threading.Thread:
    """Run a full automatic refresh in a background thread (the app keeps serving the old data meanwhile)."""
    _pending.set()

    def work():
        try:
            run(season)
        finally:
            _pending.clear()

    t = threading.Thread(target=work, name="startup-refresh", daemon=True)
    t.start()
    return t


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
