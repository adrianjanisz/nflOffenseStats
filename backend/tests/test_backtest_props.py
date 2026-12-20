"""Best Unders / Best Overs backtest: rebuilds each played week from earlier weeks only and scores the picks."""
import pandas as pd

from app import db
from app.analysis import backtest_props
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
        df = backtest_props.collect(SEASON, first_week=1)
    finally:
        factories.seed()   # back to the shared test data
    assert set(df["week"]) == {2}                         # week 1 has no earlier games to rate it with
    row = lambda pid, stat: df[(df["player_id"] == pid) & (df["stat"] == stat)].iloc[0]  # noqa: E731
    rb = row("RB1", "Rushing yards")
    assert (rb["avg"], rb["actual"]) == (100.0, 30.0)     # average from week 1 only: no peeking
    new = row("NEW1", "Receiving yards")
    assert (new["avg"], new["actual"]) == (50.0, 70.0)
    assert not set(df["player_id"]) & {"WR1", "RB2"}      # out / on IR before the game
    # RB1 is an under pick that hit; NEW1 is an over pick that hit (2-team league: every rank counts for both)
    assert backtest_props.summarize(df, "under")["by_stat"]["RB Rushing yards"] == {
        "n": 1, "hit_rate": 1.0, "actual_vs_avg": 0.3}
    assert backtest_props.summarize(df, "over")["by_stat"]["WR Receiving yards"] == {
        "n": 1, "hit_rate": 1.0, "actual_vs_avg": 1.4}


def test_summarize_compares_picks_with_everyone_else():
    rows = pd.DataFrame([
        # def_rank, def_z, vs_avg, actual, avg
        (31, -2.0, -0.20, 40, 60), (29, -1.0, -0.40, 70, 60),    # tough: under picks
        (5, 1.0, 0.20, 80, 60), (3, 1.5, 0.30, 50, 60),          # good: over picks
        (15, 0.0, 0.00, 50, 60),                                 # average
        (30, -1.5, -0.30, 1, 2),                                 # too little volume: never counted
    ], columns=["def_rank", "def_z", "vs_avg", "actual", "avg"])
    rows["season"], rows["week"], rows["n_teams"], rows["position"], rows["stat"] = 2025, 5, 32, "RB", "Rushing yards"
    under = backtest_props.summarize(rows, "under")
    assert under["picks"] == {"n": 2, "hit_rate": 0.5, "actual_vs_avg": round((40 / 60 + 70 / 60) / 2, 3)}
    assert under["baseline"] == {"n": 3, "hit_rate": round(2 / 3, 3), "actual_vs_avg": round((80 + 50 + 50) / 180, 3)}
    assert under["by_rank"]["28-32"]["n"] == 2 and under["by_rank"]["1-5"]["n"] == 2
    over = backtest_props.summarize(rows, "over")
    assert over["picks"] == {"n": 2, "hit_rate": 0.5, "actual_vs_avg": round((80 / 60 + 50 / 60) / 2, 3)}
    assert over["baseline"]["n"] == 3 and over["baseline"]["hit_rate"] == round(1 / 3, 3)
    assert over["top_by_pct"]["n"] == 2
    assert backtest_props.summarize(pd.DataFrame(), "over")["picks"]["n"] == 0
