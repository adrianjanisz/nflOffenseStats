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
        assert all(m["lean"] in ("good", "average", "tough") and m["reason"] for m in side["matchups"])
    # Players who are out never get a matchup (WR1 is Out, RB2 is on reserve/IR)
    flagged = {m["player_id"] for side in body["sides"] for m in side["matchups"]}
    assert not flagged & {"WR1", "RB2"}


def test_week_one_has_no_breakdown(client):
    body = client.get("/api/props", params={"season": SEASON, "week": 1}).json()
    assert body["game"] is not None and body["sides"] == []


def test_key_players_always_listed(client):
    """AAA's key players show up whatever the matchup: RB1 (20 carries) and NEW1 (traded in, 6 targets)."""
    body = client.get("/api/props", params={"season": SEASON, "week": 2, "game_id": "G2"}).json()
    aaa = next(s for s in body["sides"] if s["offense"] == "AAA")["matchups"]
    rows = {(m["player_id"], m["stat"]) for m in aaa}
    assert {("RB1", "Rushing yards"), ("RB1", "Receiving yards"), ("RB1", "Receptions")} <= rows
    assert ("NEW1", "Receiving yards") in rows and ("NEW1", "Receptions") in rows
    catches = next(m for m in aaa if (m["player_id"], m["stat"]) == ("RB1", "Receptions"))
    assert "RB receptions" in catches["reason"]      # rated against what the defense allows to RBs, not WRs
    order = [m["player_id"] for m in aaa]
    assert order.index("RB1") < order.index("NEW1")  # RBs before WRs, each player's rows together


def test_lean_labels():
    """Good = defense ranks top 10 in that stat allowed, Average = 11th-22nd, Tough = bottom 10 (of 32)."""
    import pandas as pd
    from app.analysis import props
    teams = [f"T{i}" for i in range(1, 33)]
    league = pd.DataFrame({"rush_yds": [140.0 - i for i in range(32)], "ypc": [5.0 - i / 20 for i in range(32)]},
                          index=teams)
    T = {"def": league, "def_rank": pd.DataFrame({"rush_yds": range(1, 33), "ypc": range(1, 33)}, index=teams)}
    back = pd.DataFrame({"player_name": ["Lead Back"], "position": ["RB"], "status": [None], "injury": [None],
                         "carries_pg": [18.0], "rush_yds_pg": [80.0], "targets_pg": [1.0], "receptions_pg": [0.5],
                         "rec_yds_pg": [4.0], "pass_att_pg": [0.0], "pass_yds_pg": [0.0], "middle_rate": [None],
                         "deep_rate": [None]}, index=["RB9"])
    lean = lambda opp: [m["lean"] for m in props._matchups(back, opp, None, T)]  # noqa: E731
    assert lean("T1") == ["good"] and lean("T10") == ["good"]
    assert lean("T11") == ["average"] and lean("T22") == ["average"]
    assert lean("T23") == ["tough"] and lean("T32") == ["tough"]


def test_qb_gets_passing_and_rushing_rows():
    """The starting QB is rated on rushing yards too, against the QB rush yards each defense allows."""
    import pandas as pd
    teams = [f"T{i}" for i in range(1, 33)]
    cols = ["pass_yds", "pass_att", "qb_rush_yds", "qb_rush_att"]
    league = pd.DataFrame({c: [300.0 - i for i in range(32)] for c in cols}, index=teams)
    ranks = pd.DataFrame({"pass_yds": [32] * 32, "pass_att": [32] * 32,
                          "qb_rush_yds": range(1, 33), "qb_rush_att": range(1, 33)}, index=teams)
    T = {"def": league, "def_rank": ranks}
    qb = pd.DataFrame({"player_name": ["Run Qb"], "position": ["QB"], "status": [None], "injury": [None],
                       "carries_pg": [8.0], "rush_yds_pg": [45.0], "targets_pg": [0.0], "receptions_pg": [0.0],
                       "rec_yds_pg": [0.0], "pass_att_pg": [30.0], "pass_yds_pg": [220.0], "middle_rate": [None],
                       "deep_rate": [None]}, index=["QB9"])
    rows = props._matchups(qb, "T3", "Run Qb", T)
    assert [(m["stat"], m["lean"]) for m in rows] == [("Passing yards", "tough"), ("Rushing yards", "good")]
    assert rows[1]["avg"] == 45.0 and rows[1]["reason"].startswith("8.0 rushes a game. T3 allows the 3rd most QB rush yards")


def test_best_unders(client):
    """Every unplayed game this week; only stats the player averages a real amount of (2-team league: every rank is
    in the bottom 10). AAA's RB1 runs for 100 a game but has only 10 receiving yards, so no receiving under for him."""
    body = client.get("/api/props/unders", params={"season": SEASON, "week": 2}).json()
    assert body["games"] == 1
    rows = {(m["player_id"], m["stat"]) for m in body["players"]}
    assert ("RB1", "Rushing yards") in rows and ("RB1", "Receiving yards") not in rows
    assert ("NEW1", "Receiving yards") in rows and ("NEW1", "Receptions") in rows
    assert not {pid for pid, _ in rows} & {"WR1", "RB2"}    # out / on IR
    rb1 = next(m for m in body["players"] if m["player_id"] == "RB1")
    assert (rb1["team"], rb1["opp"], rb1["home"], rb1["game_id"]) == ("AAA", "BBB", False, "G2")
    assert {"def_allows", "league_avg", "vs_avg", "def_rank", "reason"} <= rb1.keys()
    gaps = [m["vs_avg"] for m in body["players"]]
    assert gaps == sorted(gaps)                               # furthest below the NFL average first


def test_best_unders_skips_played_games(client):
    body = client.get("/api/props/unders", params={"season": SEASON, "week": 1}).json()
    assert body["games"] == 0 and body["players"] == []


def test_best_overs(client):
    """Same players and rules as Best Unders, sorted the other way: furthest above the NFL average first."""
    body = client.get("/api/props/overs", params={"season": SEASON, "week": 2}).json()
    assert body["side"] == "over" and body["games"] == 1
    # 2-team league: every rank is in the top 10 too, so the same eligible rows are listed
    rows = {(m["player_id"], m["stat"]) for m in body["players"]}
    assert ("RB1", "Rushing yards") in rows and ("RB1", "Receiving yards") not in rows
    gaps = [m["vs_avg"] for m in body["players"]]
    assert gaps == sorted(gaps, reverse=True)


def test_is_pick():
    """Unders: Tough (#23-32), overs: Good (#1-10), like Player Props; enough volume; never QB rushing."""
    row = {"position": "RB", "stat": "Rushing yards", "avg": 60.0}
    assert props._is_pick({**row, "def_rank": 23}, "under")            # 10th stingiest: Tough
    assert not props._is_pick({**row, "def_rank": 22}, "under")        # 11th: Average
    assert props._is_pick({**row, "def_rank": 10}, "over")             # allows the 10th most: Good
    assert not props._is_pick({**row, "def_rank": 11}, "over")
    assert not props._is_pick({**row, "def_rank": 23}, "over") and not props._is_pick({**row, "def_rank": 10}, "under")
    assert not props._is_pick({**row, "def_rank": 32, "avg": 39.9}, "under")     # too little volume for a line
    assert not props._is_pick({**row, "def_rank": 32, "stat": "Receptions"}, "under")  # Player Props only
    qb_run = {"position": "QB", "stat": "Rushing yards", "avg": 40.0}
    assert not props._is_pick({**qb_run, "def_rank": 32}, "under")     # QB rushing: didn't hold up in the backtest
    assert not props._is_pick({**qb_run, "def_rank": 1}, "over")
    assert props._is_pick({**qb_run, "stat": "Passing yards", "avg": 230.0, "def_rank": 1}, "over")


def test_best_props_rejects_unknown_side():
    with pytest.raises(ValueError):
        props.best_props(SEASON, 2, "sideways")
