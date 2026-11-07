"""Red zone and FPA logic on the hand-built 2099 season (see factories.py)."""
import pandas as pd
import pytest

from app import db
from app.analysis import common, fpa, matchups, redzone
from tests.factories import SEASON


def test_team_redzone_offense():
    off = redzone.team_redzone(SEASON, "offense").set_index("team")
    a = off.loc["AAA"]
    assert a["games"] == 1
    assert a["rz_drives"] == 2           # drives 1 and 3
    assert a["rz_td_drives"] == 1
    assert a["rz_td_pct"] == pytest.approx(0.5)
    assert a["rz_att"] == 2              # 2pt try excluded, non-RZ run excluded
    assert a["rz_tar"] == 2              # TE1 + WR1 at the 12; sack excluded
    assert a["rz_pass_att"] == 2
    assert a["rz_att_RB"] == 2 and a["rz_tar_TE"] == 1 and a["rz_tar_WR"] == 1
    assert a["rz_tds"] == 1


def test_team_redzone_defense_mirrors_offense():
    d = redzone.team_redzone(SEASON, "defense").set_index("team")
    assert d.loc["BBB", "rz_drives"] == 2   # BBB allowed AAA's two RZ drives
    assert d.loc["AAA", "rz_att_RB"] == 1


def test_player_redzone_shares():
    p = redzone.player_redzone(SEASON, "AAA").set_index("player_id")
    assert p.loc["RB1", "rz_att"] == 2 and p.loc["RB1", "rz_rush_td"] == 1
    assert p.loc["RB1", "rz_opp_share"] == pytest.approx(0.5)
    assert p.loc["WR1", "rz_tar"] == 1


def test_fpa_half_ppr():
    rb = fpa.fpa_summary(SEASON, "RB").set_index("team")
    # BBB allowed RB1: 10 + 6 + 1 + 1 = 18.0 ; AAA allowed RB2: 4 - 2 = 2.0
    assert rb.loc["BBB", "fpa_pg"] == pytest.approx(18.0)
    assert rb.loc["AAA", "fpa_pg"] == pytest.approx(2.0)
    assert rb.loc["BBB", "fpa_rank"] == 1
    te = fpa.fpa_summary(SEASON, "TE").set_index("team")
    assert te.loc["AAA", "fpa_pg"] == 0.0  # no TE stats allowed still counts the game


def test_matchups_use_prior_weeks_and_implied_totals():
    rows = {r["team"]: r for r in matchups.matchups(SEASON, 2, "RB")}
    assert rows["BBB"]["implied_pts"] == pytest.approx(24.0)  # home favored by 3, total 45
    assert rows["AAA"]["implied_pts"] == pytest.approx(21.0)
    assert rows["AAA"]["opp_fpa_pg"] == pytest.approx(18.0)
    assert rows["AAA"]["team_rz_drives_pg"] == pytest.approx(2.0)
    assert rows["AAA"]["score"] is not None


def test_head_to_head_one_game():
    from app.analysis import headtohead
    h = headtohead.head_to_head(SEASON, 2, "G2")
    assert h["game"]["game_id"] == "G2"
    away, home = h["sides"]
    assert (away["team"], away["opp"], home["team"]) == ("AAA", "BBB", "BBB")
    assert away["implied_pts"] == pytest.approx(21.0)
    drives = next(m for m in away["metrics"] if m["key"] == "rz_drives_pg")
    assert drives["off"] == pytest.approx(2.0) and drives["def"] == pytest.approx(2.0)
    rb = next(p for p in away["positions"] if p["pos"] == "RB")
    assert rb["opp_fpa_pg"] == pytest.approx(18.0) and rb["score"] is not None
    assert away["players"][0]["player_id"] == "RB1"


def test_last_n_uses_each_teams_games_not_calendar_weeks():
    """A team with a bye keeps N real games in its window."""
    rows = [{"season": 2098, "season_type": "REG", "week": w, "game_id": f"{t}{w}", "posteam": t}
            for t, weeks in (("CCC", [1, 2, 4]), ("DDD", [1, 2, 3, 4])) for w in weeks]
    db.replace_season("pbp", 2098, pd.DataFrame(rows))
    g = common.team_games(2098, through_week=4, last_n=2)
    assert sorted(g[g.team == "CCC"].week) == [2, 4]   # skips the week 3 bye
    assert sorted(g[g.team == "DDD"].week) == [3, 4]
    assert common.team_games(2098, through_week=1)["week"].max() == 1


def test_week_one_has_schedule_but_no_stats():
    rows = matchups.matchups(SEASON, 1, "RB")
    assert {r["team"] for r in rows} == {"AAA", "BBB"}
    assert all("score" not in r and "team_rz_drives_pg" not in r for r in rows)


def test_td_outlook_splits_team_tds_across_players():
    from app.analysis import headtohead
    o = headtohead.head_to_head(SEASON, 2, "G2")["td_outlook"]
    aaa = next(t for t in o["teams"] if t["team"] == "AAA")
    assert aaa["exp_tds"] > 0
    players = [p for p in o["players"] if p["team"] == "AAA"]
    # Red zone and yards shares each add up to 1, so player projections add up to the team's.
    assert sum(p["exp_tds"] for p in players) == pytest.approx(aaa["exp_tds"], abs=0.01)
    assert players[0]["player_id"] == "RB1"
    probs = [p["td_prob"] for p in o["players"]]
    assert probs == sorted(probs, reverse=True) and all(0 < p < 1 for p in probs)
    assert headtohead.head_to_head(SEASON, 1)["td_outlook"] is None  # no earlier games
