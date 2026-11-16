"""Red zone and FPA logic on the hand-built 2099 season (see factories.py)."""
import numpy as np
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


def test_td_outlook_team_totals_and_player_split():
    from app.analysis import headtohead, tdscorers
    o = headtohead.head_to_head(SEASON, 2, "G2")["td_outlook"]
    teams = {t["team"]: t for t in o["teams"]}
    # Vegas sets the total: implied points x league TDs per point (1 offensive TD in 7 points so far).
    assert teams["AAA"]["source"] == "vegas" and teams["AAA"]["exp_tds"] == pytest.approx(21 / 7, abs=0.01)
    assert teams["BBB"]["exp_tds"] == pytest.approx(24 / 7, abs=0.01)

    # Undo the pull toward the position average: what's left splits the team total exactly.
    k = tdscorers.PLAYER_SHRINK
    pos_lam = {p: -np.log(1 - r) for p, r in o["league"]["pos_td_rate"].items()}
    aaa = [p for p in o["players"] if p["team"] == "AAA"]
    raw = sum((p["exp_tds"] - k * pos_lam[p["position"]]) / (1 - k) for p in aaa)
    assert raw == pytest.approx(teams["AAA"]["exp_tds"], abs=0.01)
    assert aaa[0]["player_id"] == "RB1"
    probs = [p["td_prob"] for p in o["players"]]
    assert probs == sorted(probs, reverse=True) and all(0 < p < 1 for p in probs)
    assert headtohead.head_to_head(SEASON, 1)["td_outlook"] is None  # no earlier games


def test_td_outlook_injuries():
    from app.analysis import headtohead
    o = headtohead.head_to_head(SEASON, 2, "G2")["td_outlook"]
    ranked = {p["player_id"]: p for p in o["players"]}
    listed = {p["player_id"]: p for p in o["injuries"]}

    assert "WR1" not in ranked                                      # Out: removed...
    assert listed["WR1"]["status"] == "Out" and listed["WR1"]["excluded"]
    assert listed["WR1"]["injury"] == "Hamstring" and listed["WR1"]["usual_yard_share"] > 0
    aaa = [p for p in o["players"] if p["team"] == "AAA"]
    assert sum(p["yard_share"] for p in aaa) == pytest.approx(1.0)  # ...and his work goes to teammates

    assert ranked["RB1"]["status"] == "Questionable"               # Questionable: still ranked, flagged
    assert listed["RB1"]["excluded"] is False

    assert "RB2" not in ranked and listed["RB2"]["status"] == "Reserve/IR"  # from the weekly roster
    assert [p["excluded"] for p in o["injuries"]] == sorted((p["excluded"] for p in o["injuries"]), reverse=True)


def test_team_with_no_red_zone_plays():
    """Regression: a team with zero red zone plays in the window used to crash Head-to-Head."""
    rows = [{"season": 2097, "season_type": "REG", "week": 1, "game_id": "Z1", "posteam": t, "defteam": o,
             "fixed_drive": 1, "yardline_100": yl, "play_type": "run", "rush_attempt": 1,
             "rusher_player_id": f"{t}-RB", "rusher_player_name": f"{t} Rb"}
            for t, o, yl in (("ZZZ", "YYY", 60), ("YYY", "ZZZ", 10))]
    db.replace_season("pbp", 2097, pd.DataFrame(rows))
    p = redzone.player_redzone(2097, "ZZZ")
    assert p.empty and "rz_opp_share" in p.columns
    assert redzone.player_redzone(2097, "YYY")["rz_att"].tolist() == [1]
    off = redzone.team_redzone(2097, "offense").set_index("team")
    assert off.loc["ZZZ", "rz_drives"] == 0 and off.loc["YYY", "rz_drives"] == 1


def test_fpa_allowed_is_adjusted_for_offenses_faced():
    """A, B, C play each other once. B and C both allow 20 RB points a game, but B faced the best offense."""
    games = [("G1", 1, "A", "B", 20, 10), ("G2", 2, "A", "C", 30, 10), ("G3", 3, "B", "C", 10, 20)]
    pbp, pw = [], []
    for gid, wk, t1, t2, pts1, pts2 in games:
        for off, dfn, pts in ((t1, t2, pts1), (t2, t1, pts2)):
            pbp.append({"season": 2096, "season_type": "REG", "week": wk, "game_id": gid, "posteam": off, "defteam": dfn})
            pw.append({"player_id": f"{off}-RB", "position": "RB", "season": 2096, "week": wk, "season_type": "REG",
                       "game_id": gid, "team": off, "opponent_team": dfn, "rushing_yards": pts * 10})
    db.replace_season("pbp", 2096, pd.DataFrame(pbp))
    db.replace_season("player_week", 2096, pd.DataFrame(pw))
    t = fpa.position_production(2096, "RB").set_index("team")
    assert t.loc["B", "def_fpa_pg"] == t.loc["C", "def_fpa_pg"] == 20
    assert t.loc["B", "def_fpa_adj_pg"] == pytest.approx(16.67, abs=0.01)  # faced A (usually 25)
    assert t.loc["C", "def_fpa_adj_pg"] == pytest.approx(21.67, abs=0.01)
    assert t.loc["A", "def_fpa_adj_pg"] == pytest.approx(11.67, abs=0.01)
    assert t["off_fp_pg"].to_dict() == {"A": 25.0, "B": 10.0, "C": 15.0}


def test_current_week_rolls_over_on_tuesday():
    """Week 1: Thu Sep 8 - Mon Sep 12. Week 2: Thu Sep 15 - Mon Sep 19. Week 3: Sun Sep 25 only."""
    from datetime import date
    days = {1: ["2095-09-08", "2095-09-11", "2095-09-12"], 2: ["2095-09-15", "2095-09-18", "2095-09-19"],
            3: ["2095-09-25"]}
    rows = [{"game_id": f"W{w}-{i}", "season": 2095, "game_type": "REG", "week": w, "gameday": d,
             "home_team": "AAA", "away_team": "BBB"} for w, ds in days.items() for i, d in enumerate(ds)]
    db.replace_season("schedule", 2095, pd.DataFrame(rows))
    cw = lambda d: matchups.current_week(2095, date.fromisoformat(d))  # noqa: E731
    assert cw("2095-08-01") == (1, date(2095, 9, 13))   # preseason: week 1, week 2 opens Tuesday Sep 13
    assert cw("2095-09-12") == (1, date(2095, 9, 13))   # Monday night: still week 1
    assert cw("2095-09-13") == (2, date(2095, 9, 20))   # Tuesday: week 2 opens
    assert cw("2095-09-20") == (3, None)                # last week: nothing opens after it
    assert cw("2096-01-01") == (3, None)                # after the season: stays on the last week


def test_player_spelled_differently_on_runs_and_catches_is_one_player():
    rows = [{"season": 2094, "season_type": "REG", "week": 1, "game_id": "R1", "posteam": "AAA", "defteam": "BBB",
             "fixed_drive": 1, "yardline_100": 10, "play_type": pt, **kw}
            for pt, kw in (("run", {"rush_attempt": 1, "rusher_player_id": "BR", "rusher_player_name": "Bi.Robinson"}),
                           ("pass", {"pass_attempt": 1, "receiver_player_id": "BR", "receiver_player_name": "B.Robinson"}))]
    db.replace_season("pbp", 2094, pd.DataFrame(rows))
    p = redzone.player_redzone(2094, "AAA")
    assert len(p) == 1
    assert p.iloc[0][["player_id", "player_name", "rz_att", "rz_tar", "rz_opps"]].tolist() == ["BR", "Bi.Robinson", 1, 1, 2]


def test_traded_player_counts_games_with_previous_team():
    from app.analysis import headtohead
    o = headtohead.head_to_head(SEASON, 2, "G2")["td_outlook"]
    new = next(p for p in o["players"] if p["player_id"] == "NEW1")
    assert new["team"] == "AAA" and new["joined_from"] == "BBB"
    # 50 yards for BBB in 1 game vs RB1's 110 for AAA in the same span: 50 / (110 + 50) of AAA's yards
    assert new["yard_share"] == pytest.approx(50 / 160, abs=0.001)
    assert all(p["player_id"] != "NEW1" for p in o["players"] if p["team"] == "BBB")
