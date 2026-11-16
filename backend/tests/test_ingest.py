"""Ingest pipeline: validation, failure isolation, and keeping the last good data."""
import pandas as pd
import pytest

from app import db
from app.ingest import run_all
from app.sources import nflverse
from tests.factories import SEASON


def _pbp_count():
    return db.cursor().execute("SELECT count(*) FROM pbp WHERE season = ?", [SEASON]).fetchone()[0]


def test_failed_source_is_logged_and_keeps_last_good_data(monkeypatch):
    before = _pbp_count()
    # Bad download: only 2 teams -> validation must reject it before anything is written.
    monkeypatch.setattr(nflverse, "fetch_pbp", lambda s: pd.DataFrame({"posteam": ["AAA", "BBB"]}))
    monkeypatch.setitem(run_all.JOBS, "schedule", lambda s: 7)  # a healthy source
    results = {r["source"]: r for r in run_all.run(SEASON, only=["schedule", "pbp"])}

    assert results["schedule"]["status"] == "success" and results["schedule"]["rows"] == 7
    assert results["pbp"]["status"] == "error" and "expected 32 teams" in results["pbp"]["error"]
    assert _pbp_count() == before
    assert not run_all.is_running()
    logged = db.query_df("SELECT source, status FROM ingest_runs WHERE season = ?", [SEASON])
    assert {("pbp", "error"), ("schedule", "success")} <= set(map(tuple, logged.values))


def test_replace_season_is_idempotent_and_scoped():
    df = pd.DataFrame({"season": [SEASON, SEASON], "x": [1, 2]})
    db.replace_season("idem_test", SEASON, df)
    db.replace_season("idem_test", SEASON, df)
    db.replace_season("idem_test", SEASON + 1, df.assign(season=SEASON + 1))
    counts = dict(db.cursor().execute(
        "SELECT season, count(*) FROM idem_test GROUP BY season").fetchall())
    assert counts == {SEASON: 2, SEASON + 1: 2}


def test_source_schema_change_is_detected(monkeypatch, tmp_path):
    path = tmp_path / "pbp.parquet"
    pd.DataFrame({"game_id": ["x"]}).to_parquet(path)
    monkeypatch.setattr(nflverse, "_download", lambda url, dest: path)
    with pytest.raises(ValueError, match="missing expected columns"):
        nflverse.fetch_pbp(SEASON)


def test_column_that_started_empty_accepts_values_later():
    db.replace_season("types_test", 1, pd.DataFrame({"season": [1], "roof": [None]}))
    db.replace_season("types_test", 2, pd.DataFrame({"season": [2], "roof": ["dome"]}))
    db.replace_season("types_test", 2, pd.DataFrame({"season": [2], "roof": ["open"]}))
    rows = db.cursor().execute("SELECT season, roof FROM types_test ORDER BY season").fetchall()
    assert rows == [(1, None), (2, "open")]


def test_startup_refresh_only_when_data_is_stale():
    from datetime import datetime, timedelta
    now = datetime(2090, 11, 16, 12, 0)
    log = lambda source, hours_ago: db.cursor().execute(  # noqa: E731
        "INSERT INTO ingest_runs VALUES (?, 2090, ?, ?, 'success', 1, NULL)",
        [source, now - timedelta(hours=hours_ago), now - timedelta(hours=hours_ago)])
    assert run_all.needs_refresh(2090, now)                      # never refreshed
    for source in run_all.CORE_SOURCES:
        log(source, 2)
    assert not run_all.needs_refresh(2090, now)                  # 2 hours old: use what's there
    assert run_all.needs_refresh(2090, now + timedelta(hours=11))  # now 13 hours old
    log("pbp", 20)  # an older success doesn't matter, the latest one does
    assert not run_all.needs_refresh(2090, now)


def test_background_refresh_reports_running_until_done(monkeypatch):
    import threading
    release = threading.Event()
    monkeypatch.setattr(run_all, "run", lambda season: release.wait(5))
    t = run_all.start_background(2090)
    assert run_all.is_running()          # the app shows "Refreshing…" right away
    release.set(); t.join(5)
    assert not run_all.is_running()
