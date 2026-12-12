"""Best Unders backtest: rebuilds each played week from earlier weeks only and scores the picks."""
import pandas as pd

from app import db
from app.analysis import backtest_unders
from tests import factories
from tests.factories import SEASON


def test_collect_scores_each_pick_with_what_happened():
    """Play week 2 (BBB 10, AAA 3): RB1 runs for 30 (under his week-1 100), NEW1 catches 6 for 70 (over his 50)."""
    pw = db.query_df("SELECT * FROM player_week WHERE season = ?", [SEASON])
    week2 = pw[pw["player_id"].isin(["RB1", "NEW1"])].copy()
    week2["week"], week2["game_id"], week2["opponent_team"] = 2, "G2", "BBB"
    week2.loc[week2["player_id"] == "RB1", ["rushing_yards", "receiving_yards"]] = [30, 5]
    week2.loc[week2["player_id"] == "NEW1", ["team", "receptions", "receiving_yards"]] = ["AAA", 6, 70]
    try:
        db.replace_season("player_week", SEASON, pd.concat([pw, week2]))
        db.cursor().execute("UPDATE schedule SET home_score = 10, away_score = 3 WHERE season = ? AND game_id = 'G2'",
                            [SEASON])
        df = backtest_unders.collect(SEASON, first_week=1)
    finally:
        factories.seed()   # back to the shared test data
    assert set(df["week"]) == {2}                         # week 1 has no earlier games to rate it with
    row = lambda pid, stat: df[(df["player_id"] == pid) & (df["stat"] == stat)].iloc[0]  # noqa: E731
    rb = row("RB1", "Rushing yards")
    assert (rb["avg"], rb["actual"], rb["under"]) == (100.0, 30.0, True)   # average from week 1 only: no peeking
    assert rb["flagged"] and rb["eligible"]
    new = row("NEW1", "Receiving yards")
    assert (new["avg"], new["actual"], new["under"]) == (50.0, 70.0, False)
    assert not set(df["player_id"]) & {"WR1", "RB2"}      # out / on IR before the game


def test_summarize_compares_picks_with_everyone_else():
    rows = pd.DataFrame([
        # season, week, flagged, eligible, def_rank, def_z, vs_avg, actual, avg
        (2025, 5, True, True, 31, -2.0, -0.20, 40, 60), (2025, 5, True, True, 29, -1.0, -0.40, 70, 60),
        (2025, 5, False, True, 5, 1.0, 0.20, 80, 60), (2025, 5, False, True, 15, 0.0, 0.00, 50, 60),
        (2025, 5, False, False, 30, -1.5, -0.30, 1, 2),   # too little volume: never counted
    ], columns=["season", "week", "flagged", "eligible", "def_rank", "def_z", "vs_avg", "actual", "avg"])
    rows["position"], rows["stat"] = "RB", "Rushing yards"
    rows["under"], rows["ratio"] = rows["actual"] < rows["avg"], rows["actual"] / rows["avg"]
    s = backtest_unders.summarize(rows)
    assert s["picks"] == {"n": 2, "under_rate": 0.5, "actual_vs_avg": round((40 / 60 + 70 / 60) / 2, 3)}
    assert s["baseline"]["n"] == 2 and s["baseline"]["under_rate"] == 0.5
    assert s["by_rank"]["28-32"]["n"] == 2 and s["by_rank"]["1-10"]["n"] == 1
    assert s["by_stat"]["RB Rushing yards"]["n"] == 2
    assert backtest_unders.summarize(pd.DataFrame())["picks"]["n"] == 0
