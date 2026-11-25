"""Moneyline view: Vegas odds -> win chance, and the team stats shown next to them."""
import pytest

from app.analysis import moneyline
from tests.factories import SEASON


def test_american_odds_to_win_chance():
    assert moneyline.american_to_prob(-150) == pytest.approx(0.6)
    assert moneyline.american_to_prob(130) == pytest.approx(100 / 230)
    home, away = moneyline.no_vig(-150, 130)
    assert home + away == pytest.approx(1.0)          # bookmaker's margin removed
    assert home == pytest.approx(0.6 / (0.6 + 100 / 230))
    assert moneyline.no_vig(None, 130) == (None, None)


def test_week_odds_and_team_stats(client):
    body = client.get("/api/moneyline", params={"season": SEASON, "week": 2}).json()
    assert body["week"] == 2 and len(body["games"]) == 1
    g = body["games"][0]
    away, home = g["away"], g["home"]
    assert (away["team"], home["team"]) == ("AAA", "BBB")
    assert (away["moneyline"], home["moneyline"]) == (130, -150)
    assert (away["decimal_odds"], home["decimal_odds"]) == (2.3, 1.67)
    assert away["win_prob"] + home["win_prob"] == pytest.approx(1.0, abs=0.002)
    assert home["win_prob"] > away["win_prob"]
    assert away["implied_pts"] == pytest.approx(21.0)
    # Week 1: AAA beat BBB 7-0; BBB's RB lost a fumble
    a, b = away["stats"], home["stats"]
    assert (a["record"], b["record"]) == ("1-0", "0-1")
    assert (a["last3"], b["last3"]) == ("W", "L")
    assert (a["ppg"], a["pa_pg"], a["ppg_rank"], b["ppg_rank"]) == (7.0, 0.0, 1, 2)
    assert (a["to_diff"], b["to_diff"], a["to_diff_rank"]) == (1, -1, 1)


def test_week_one_has_odds_but_no_stats(client):
    g = client.get("/api/moneyline", params={"season": SEASON, "week": 1}).json()["games"][0]
    assert g["home"]["stats"] == {} and g["away"]["stats"] == {}


def test_decimal_odds():
    assert [moneyline.decimal_odds(v) for v in (195, -238, 100, -110, None)] == [2.95, 1.42, 2.0, 1.91, None]


def test_starting_qb_comes_from_sleeper_depth_chart(client):
    """BBB's QB1 is on IR (like Lamar), so the next healthy QB on the depth chart starts (like Brissett)."""
    import pandas as pd
    from app import db
    rows = [{"season": SEASON, "fetched_at": pd.Timestamp("2099-01-01"), "sleeper_id": n, "gsis_id": None,
             "full_name": n, "name_key": n.lower().replace(" ", ""), "last_key": n.split()[-1].lower(), "team": "BBB",
             "position": "QB", "injury_status": inj, "injury_body_part": None, "practice_participation": None,
             "roster_status": "Active", "depth_chart_position": "QB", "depth_chart_order": order}
            for n, inj, order in (("Hurt Starter", "IR", 1), ("New Starter", "Questionable", 2), ("Third String", None, 3))]
    db.replace_season("sleeper_status", SEASON, pd.DataFrame(rows))
    try:
        qb = client.get("/api/moneyline", params={"season": SEASON, "week": 2}).json()["games"][0]["home"]["qb"]
        assert qb["name"] == "New Starter" and qb["status"] == "Questionable" and qb["source"] == "Sleeper depth chart"
    finally:
        db.cursor().execute("DELETE FROM sleeper_status WHERE season = ?", [SEASON])


def test_recent_schedule_uses_last_three_opponents_records():
    """AAA's last 3 opponents went 5-1 against everyone else; their games against AAA don't count."""
    import pandas as pd
    games = [  # week, home, away, winner
        (1, "AAA", "EEE", "AAA"),  # week 1 is outside AAA's last 3
        (2, "BBB", "AAA", "BBB"), (3, "AAA", "CCC", "AAA"), (4, "DDD", "AAA", "AAA"),
        (5, "BBB", "EEE", "BBB"), (6, "CCC", "EEE", "CCC"), (7, "BBB", "CCC", "BBB"), (8, "DDD", "EEE", "DDD"),
    ]
    rows = []
    for week, home, away, win in games:
        for team, opp in ((home, away), (away, home)):
            rows.append({"week": week, "team": team, "opp": opp, "home": team == home, "res": "W" if team == win else "L"})
    side = pd.DataFrame(rows).sort_values("week")
    sos = moneyline._recent_schedule(side)
    # BBB 2-0, CCC 1-1, DDD 1-0 (games vs AAA left out)
    assert sos.loc["AAA", "sos_record"] == "4-1"
    assert sos.loc["AAA", "sos_games"] == [{"opp": "BBB", "home": False, "record": "2-0"},
                                           {"opp": "CCC", "home": True, "record": "1-1"},
                                           {"opp": "DDD", "home": False, "record": "1-0"}]
    assert sos.loc["AAA", "sos_pct"] == pytest.approx(0.8)
