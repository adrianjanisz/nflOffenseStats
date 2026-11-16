"""Sleeper live injury status: parsing, matching to our players, and call limits."""
from datetime import datetime, timedelta

import pandas as pd
import pytest

from app import db
from app.analysis import headtohead, tdscorers
from app.ingest import run_all
from app.sources import sleeper
from app.teams import last_name_key, name_key
from tests.factories import SEASON


def sleeper_row(season, team, name, pos, status, gsis=None, last=None, body="Groin"):
    return {"season": season, "fetched_at": pd.Timestamp("2099-01-01 12:00"), "sleeper_id": name,
            "gsis_id": gsis, "full_name": name, "name_key": name_key(name),
            "last_key": name_key(last) if last else last_name_key(name), "team": team, "position": pos,
            "injury_status": status, "injury_body_part": body, "practice_participation": None,
            "roster_status": "Active"}


def test_parse_keeps_skill_players_and_maps_teams():
    raw = {
        "1": {"full_name": "Puka Nacua", "last_name": "Nacua", "team": "LAR", "position": "WR",
              "injury_status": "Questionable", "gsis_id": " 00-0039075 "},
        "2": {"full_name": "Some Kicker", "team": "KC", "position": "K"},
        "3": {"full_name": "Free Agent", "team": None, "position": "RB"},
    }
    df = sleeper.parse(raw, SEASON, pd.Timestamp.now())
    assert df[["team", "name_key", "gsis_id", "injury_status"]].values.tolist() == [
        ["LA", "pukanacua", "00-0039075", "Questionable"]]


@pytest.mark.parametrize("a, b", [("Kenneth Walker III", "Kenneth Walker"), ("D.J. Moore", "DJ Moore"),
                                  ("Amon-Ra St. Brown", "Amon-Ra St Brown"), ("Marvin Harrison Jr.", "Marvin Harrison")])
def test_name_key_ignores_punctuation_and_suffixes(a, b):
    assert name_key(a) == name_key(b)


def test_apply_sleeper_matching_and_union_rule():
    db.replace_season("sleeper_status", 2093, pd.DataFrame([
        sleeper_row(2093, "AAA", "Kenneth Walker III", "RB", "Out"),            # by name
        sleeper_row(2093, "AAA", "Zonovan Knight", "RB", "Out", last="Knight"),  # nickname "Bam Knight"
        sleeper_row(2093, "AAA", "Tight End", "TE", "Questionable"),
        sleeper_row(2093, "AAA", "Ignored By Id", "WR", "Out", gsis="WR9"),      # by NFL id
        sleeper_row(2093, "AAA", "Ruled Back In", "WR", None),
    ]))
    players = pd.DataFrame({"player_name": ["Kenneth Walker", "Bam Knight", "Tight End", "Different Name", "Ruled Back In"],
                            "position": ["RB", "RB", "TE", "WR", "WR"]},
                           index=["KW", "BK", "TE", "WR9", "RB9"])
    info = {"RB9": {"status": "Out", "injury": "Knee", "practice": None, "source": "Injury report"}}
    updated = tdscorers._apply_sleeper(2093, "AAA", players, info)
    assert updated == "2099-01-01 12:00"
    assert info["KW"]["status"] == "Out" and info["KW"]["source"] == "Sleeper (live)"
    assert info["BK"]["status"] == "Out"
    assert info["WR9"]["status"] == "Out"
    assert info["TE"]["status"] == "Questionable"
    assert info["RB9"]["status"] == "Out" and info["RB9"]["source"] == "Injury report"  # out if either says so


def test_head_to_head_drops_player_sleeper_rules_out():
    """RB1 is only Questionable on the official report; Sleeper has him Out on game day."""
    db.replace_season("sleeper_status", SEASON, pd.DataFrame([sleeper_row(SEASON, "AAA", "Rb One", "RB", "Out", gsis="RB1")]))
    try:
        o = headtohead.head_to_head(SEASON, 2, "G2")["td_outlook"]
        assert "RB1" not in {p["player_id"] for p in o["players"]}
        rb1 = next(i for i in o["injuries"] if i["player_id"] == "RB1")
        assert rb1["excluded"] and rb1["status"] == "Out" and rb1["status_source"] == "Sleeper (live)"
        assert o["injuries_updated"] == "2099-01-01 12:00"
    finally:
        db.cursor().execute("DELETE FROM sleeper_status WHERE season = ?", [SEASON])


def test_sleeper_call_limits(monkeypatch):
    calls = []
    monkeypatch.setattr(sleeper, "fetch_statuses",
                        lambda s: calls.append(s) or pd.DataFrame([sleeper_row(s, "AAA", "A B", "RB", None)]))
    status = lambda results: results[0]["status"]  # noqa: E731
    assert status(run_all.run(2092, only=["sleeper"], manual=True)) == "success"
    assert status(run_all.run(2092, only=["sleeper"], manual=True)) == "skipped"   # clicked again too soon
    assert status(run_all.run(2092, only=["sleeper"])) == "skipped"                # scheduled: once a day
    monkeypatch.setattr(run_all, "SLEEPER_MANUAL_EVERY", timedelta(0))
    assert status(run_all.run(2092, only=["sleeper"], manual=True)) == "success"
    assert len(calls) == 2
    last = db.cursor().execute("SELECT max(finished_at) FROM ingest_runs WHERE source='sleeper' AND season=2092 "
                               "AND status='success'").fetchone()[0]
    assert datetime.now() - last < timedelta(minutes=1)


def test_refresh_endpoint_sources(client, monkeypatch):
    calls = []
    monkeypatch.setattr(run_all, "run", lambda season, only, manual: calls.append((season, only, manual)))
    r = client.post("/api/refresh", params={"season": SEASON, "sources": "sleeper"})
    assert r.json()["sources"] == ["sleeper"] and calls == [(SEASON, ["sleeper"], True)]
    assert client.post("/api/refresh", params={"sources": "nope"}).status_code == 422
