"""End-to-end sweep on real nflverse data.

Runs the real ingest jobs on the files already downloaded to backend/data/raw (no network),
then calls every endpoint the app uses across early, current and late weeks. This catches
real-data problems the hand-built season can't (missing values, byes, odd plays, NaN in JSON).
Skipped when the raw files aren't there (e.g. a fresh clone or CI).
"""
import re
from pathlib import Path

import pytest

from app import config
from app.ingest import run_all
from app.sources import nflverse

pytestmark = pytest.mark.realdata

REAL_RAW = config.BACKEND_DIR / "data" / "raw"
pbp_files = sorted((REAL_RAW / "pbp").glob("*.parquet")) if REAL_RAW.exists() else []
SEASON = int(re.match(r"\d{4}", pbp_files[-1].stem).group()) if pbp_files else None
POSITIONS = ["QB", "RB", "WR", "TE"]


@pytest.fixture(scope="module")
def real(client):
    needed = [REAL_RAW / "pbp" / f"{SEASON}.parquet", REAL_RAW / "player_week" / f"{SEASON}.parquet",
              REAL_RAW / "schedule" / "games.csv"]
    if SEASON is None or not all(p.exists() for p in needed):
        pytest.skip("no downloaded data in backend/data/raw (run the ingest once)")

    mp = pytest.MonkeyPatch()
    # Serve the downloaded files instead of the network; everything else is the real pipeline.
    mp.setattr(nflverse, "_download", lambda url, dest: REAL_RAW / Path(dest).parent.name / Path(dest).name)
    optional = [name for name in ("injuries", "rosters") if (REAL_RAW / name / f"{SEASON}.parquet").exists()]
    results = run_all.run(SEASON, only=["schedule", "pbp", "player_week", *optional])
    mp.undo()
    assert all(r["status"] == "success" for r in results), results

    status = client.get("/api/status", params={"season": SEASON}).json()
    return client, status


def get(client, path, **params):
    params = {k: v for k, v in params.items() if v is not None}  # like the frontend's api()
    r = client.get(f"/api/{path}", params={"season": SEASON, **params})
    assert r.status_code == 200, f"{path} {params}: {r.status_code} {r.text[:300]}"
    return r.json()


def sweep_weeks(status):
    latest, nxt = status["latest_week"], status["next_week"]
    return sorted({1, 2, latest, nxt, 18} - {0})


def test_status(real):
    _, status = real
    assert 1 <= status["latest_week"] <= 18 and 1 <= status["next_week"] <= 18


def test_matchups_every_position(real):
    client, status = real
    for week in sweep_weeks(status):
        games = get(client, "schedule", week=week)
        for pos in POSITIONS:
            rows = get(client, "matchups", week=week, pos=pos)["rows"]
            assert len(rows) == 2 * len(games)
            for r in rows:
                if week > 1 and week <= status["latest_week"] + 1:
                    assert r["score"] is not None and 0 <= r["score"] <= 100, r
    for win in (3, 5):
        assert get(client, "matchups", week=status["next_week"], pos="RB", last_n=win)["rows"]


def test_head_to_head_every_game_of_next_week(real):
    client, status = real
    week = status["next_week"]
    games = get(client, "headtohead", week=week)["games"]
    assert games
    for g in games:
        h = get(client, "headtohead", week=week, game_id=g["game_id"])
        assert h["game"]["game_id"] == g["game_id"] and len(h["sides"]) == 2
        for side in h["sides"]:
            assert len(side["metrics"]) == 8 and len(side["positions"]) == 4
            for m in side["metrics"]:
                assert m["off"] is not None and 1 <= m["off_rank"] <= 32
                assert m["def"] is not None and 1 <= m["def_rank"] <= 32
            assert side["players"]
        o = h["td_outlook"]
        assert len(o["teams"]) == 2 and 0 < len(o["players"]) <= 10
        ranked = {p["player_id"] for p in o["players"]}
        assert not any(i["excluded"] and i["player_id"] in ranked for i in o["injuries"])
        probs = [p["td_prob"] for p in o["players"]]
        assert probs == sorted(probs, reverse=True) and all(0 < p < 1 for p in probs)
    for week in (1, 18):
        get(client, "headtohead", week=week)


def test_redzone_and_fpa_tables(real):
    client, _ = real
    for side in ("offense", "defense"):
        for win in (None, 3):
            teams = get(client, "redzone/teams", side=side, last_n=win)
            assert len(teams) == 32
            assert all(t["rz_drives"] <= t["games"] * 15 for t in teams)
    players = get(client, "redzone/players", limit=50)
    assert players and all(0 < p["rz_opp_share"] <= 1 for p in players)
    for pos in POSITIONS:
        fpa = get(client, "fpa/weekly", pos=pos)
        assert len(fpa) == 32 and all(f["fpa_pg"] >= 0 for f in fpa)


def test_head_to_head_when_a_team_has_no_red_zone_plays(real):
    """Find every real case of a team with zero red zone plays in a window and open that game."""
    from app import db
    client, status = real
    cases = db.query_df(
        """
        WITH g AS (SELECT DISTINCT posteam AS team, game_id, week FROM pbp
                   WHERE season = ? AND season_type = 'REG' AND posteam IS NOT NULL),
             rz AS (SELECT DISTINCT posteam AS team, game_id FROM pbp
                    WHERE season = ? AND yardline_100 <= 20 AND play_type IN ('run', 'pass'))
        SELECT w.week, g.team, count(rz.game_id) AS rz_games,
               count(rz.game_id) FILTER (WHERE g.week >= w.week - 3) AS rz_games_last3
        FROM (SELECT DISTINCT week FROM g) w JOIN g ON g.week < w.week
        LEFT JOIN rz ON rz.team = g.team AND rz.game_id = g.game_id
        GROUP BY w.week, g.team HAVING count(rz.game_id) = 0 OR count(rz.game_id) FILTER (WHERE g.week >= w.week - 3) = 0
        """, [SEASON, SEASON])
    for c in cases.itertuples():
        game = db.query_df("SELECT game_id FROM schedule WHERE season = ? AND week = ? AND ? IN (home_team, away_team)",
                           [SEASON, int(c.week), c.team])
        if game.empty:
            continue
        last_n = None if c.rz_games == 0 else 3
        h = get(client, "headtohead", week=int(c.week), game_id=game.game_id[0], last_n=last_n)
        assert h["game"]["game_id"] == game.game_id[0]


def test_moneyline_view(real):
    client, status = real
    games = get(client, "moneyline", week=status["current_week"])["games"]
    assert games
    for g in games:
        if g["home"]["win_prob"] is not None:
            assert g["home"]["win_prob"] + g["away"]["win_prob"] == pytest.approx(1.0, abs=0.002)
        for side in ("home", "away"):
            ranks = [v for k, v in g[side]["stats"].items() if k.endswith("_rank")]
            assert ranks and all(1 <= r <= 32 for r in ranks)


def test_player_props_every_game(real):
    client, status = real
    week = status["current_week"]
    for g in get(client, "props", week=week)["games"]:
        p = get(client, "props", week=week, game_id=g["game_id"])
        assert len(p["sides"]) == 2
        for side in p["sides"]:
            lines = side["outliers"] + side["targets"] + side["run"] + side["offense_run"]
            assert len(lines) >= 20 and all(1 <= l["rank"] <= 32 for l in lines)
            assert side["qb"] and side["qb"]["name"]
