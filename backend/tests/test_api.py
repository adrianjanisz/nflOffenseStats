"""HTTP layer: every route responds, bad input is rejected, missing data never causes a 500."""
import pytest

from app.ingest import run_all
from tests.factories import SEASON

ROUTES = [
    "/api/status",
    "/api/schedule?week=2",
    "/api/matchups?week=2&pos=QB",
    "/api/matchups?week=2&pos=TE&last_n=3",
    "/api/matchups/grid?week=2",
    "/api/moneyline?week=2",
    "/api/props?week=2",
    "/api/props/unders?week=2",
    "/api/props/overs?week=2",
    "/api/headtohead?week=2",
    "/api/headtohead?week=2&game_id=G2&last_n=1",
    "/api/fpa/weekly?pos=WR",
    "/api/fpa/yahoo?pos=RB&mode=total",
    "/api/redzone/teams?side=offense",
    "/api/redzone/teams?side=defense&last_n=5",
    "/api/redzone/players?team=AAA&limit=5",
]


@pytest.mark.parametrize("season", [SEASON, 1990], ids=["seeded", "no-data"])
@pytest.mark.parametrize("route", ROUTES)
def test_routes_respond(client, route, season):
    r = client.get(route, params={"season": season})
    assert r.status_code == 200, r.text


def test_matchup_payload(client):
    body = client.get("/api/matchups", params={"season": SEASON, "week": 2, "pos": "RB"}).json()
    rows = {r["team"]: r for r in body["rows"]}
    assert set(rows) == {"AAA", "BBB"}
    aaa = rows["AAA"]
    assert aaa["opp"] == "BBB" and aaa["home"] is False
    assert aaa["opp_yahoo_rank"] == 1 and aaa["opp_yahoo_pts_against"] == 18.0
    assert 0 <= aaa["score"] <= 100
    assert set(aaa["score_parts"]) <= set(body["score_components"])
    # Implied totals are ranked against every implied total this season (here: 21 and 24).
    assert aaa["score_parts"]["implied_pts"] == 25.0 and rows["BBB"]["score_parts"]["implied_pts"] == 75.0


def test_status_reports_weeks(client):
    s = client.get("/api/status", params={"season": SEASON}).json()
    assert s["latest_week"] == 1 and s["next_week"] == 2
    # No game dates in the test schedule, so the current week falls back to the first unplayed week.
    assert s["current_week"] == 2 and s["next_week_opens"] is None
    assert client.get("/api/matchups", params={"season": SEASON}).json()["week"] == 2
    assert client.get("/api/headtohead", params={"season": SEASON}).json()["week"] == 2


@pytest.mark.parametrize("route", [
    "/api/matchups?pos=K",
    "/api/matchups?last_n=0",
    "/api/redzone/teams?side=special",
    "/api/fpa/yahoo?mode=weekly",
    "/api/redzone/players?limit=0",
])
def test_invalid_params_are_rejected(client, route):
    assert client.get(route).status_code == 422


def test_refresh_starts_ingest_once(client, monkeypatch):
    calls = []
    monkeypatch.setattr(run_all, "run", lambda season, only, manual: calls.append((season, only, manual)))
    body = client.post("/api/refresh", params={"season": SEASON}).json()
    assert body["started"] and body["sources"] == list(run_all.JOBS)
    assert calls == [(SEASON, None, True)]  # all sources, started by a person

    monkeypatch.setattr(run_all, "is_running", lambda: True)
    assert client.post("/api/refresh").status_code == 409


def test_matchup_grid_has_every_position(client):
    body = client.get("/api/matchups/grid", params={"season": SEASON, "week": 2}).json()
    rows = {r["team"]: r for r in body["rows"]}
    assert set(rows) == {"AAA", "BBB"}
    assert [r["team"] for r in body["rows"]] == ["AAA", "BBB"]  # away team first within a game
    for r in rows.values():
        assert all(0 <= r[pos] <= 100 for pos in ("QB", "RB", "WR", "TE"))
        assert r["RB_parts"]["implied_pts"] is not None
    # same number as the single-position matchups endpoint
    rb = {r["team"]: r["score"] for r in client.get("/api/matchups", params={"season": SEASON, "week": 2, "pos": "RB"}).json()["rows"]}
    assert rows["AAA"]["RB"] == rb["AAA"]
