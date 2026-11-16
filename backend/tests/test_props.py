"""Player Props view: rank wording, the defensive breakdown and player matchup flags."""
import pytest

from app.analysis import props
from tests.factories import SEASON


def test_rank_wording():
    assert props._rank_words(1, 32) == "most"
    assert props._rank_words(4, 32) == "4th most"
    assert props._rank_words(29, 32) == "4th fewest"
    assert props._rank_words(32, 32) == "fewest"
    assert props._rank_words(22, 32, "highest", "lowest") == "11th lowest"
    line = props._line("pass attempts allowed", 29.1, 29, 32)
    assert line["text"] == "4th fewest pass attempts allowed (29.1)" and line["tone"] == "tough"
    assert props._line("WR receiving yards allowed", 172.4, 6, 32)["tone"] == "good"
    assert props._line("x", 1.0, 40, 32)["rank"] == 32  # never past last place


def test_game_breakdown(client):
    body = client.get("/api/props", params={"season": SEASON, "week": 2, "game_id": "G2"}).json()
    assert body["game"]["game_id"] == "G2"
    first, second = body["sides"]
    assert (first["defense"], first["offense"]) == ("AAA", "BBB")   # away defense first, like the breakdown
    assert (second["defense"], second["offense"]) == ("BBB", "AAA")
    # Week 1: BBB's defense allowed RB1 100 rushing yards and WR1 5 catches for 60
    texts = [l["text"] for sec in ("outliers", "targets", "run") for l in second[sec]]
    assert "Most WR receptions allowed (5.0)" in texts
    assert "Most WR receiving yards allowed (60.0)" in texts
    assert "Most rush yards per game allowed (100.0)" in texts
    for side in body["sides"]:
        assert all(l["tone"] in ("good", "tough", "neutral") for sec in ("outliers", "targets", "run") for l in side[sec])
        assert all(m["lean"] in ("good", "tough") and m["reason"] for m in side["matchups"])
    # Players who are out never get a matchup (WR1 is Out, RB2 is on reserve/IR)
    flagged = {m["player_id"] for side in body["sides"] for m in side["matchups"]}
    assert not flagged & {"WR1", "RB2"}


def test_week_one_has_no_breakdown(client):
    body = client.get("/api/props", params={"season": SEASON, "week": 1}).json()
    assert body["game"] is not None and body["sides"] == []
