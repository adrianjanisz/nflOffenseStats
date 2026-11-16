"""A tiny hand-built season (2099) used by the analysis and API tests.

AAA hosts BBB in week 1 (played); BBB hosts AAA in week 2 (unplayed, has Vegas lines).
Week 2 injury report / rosters: WR1 (AAA) Out, RB1 (AAA) Questionable, RB2 (BBB) on reserve/IR,
NEW1 played week 1 for BBB and is on AAA's week 2 roster (traded).
"""
import pandas as pd

from app import db
from app.sources.nflverse import INJURY_COLUMNS, PBP_COLUMNS, PLAYER_WEEK_COLUMNS, SCHEDULE_COLUMNS

SEASON = 2099


def play(**kw):
    base = {c: None for c in PBP_COLUMNS}
    base.update(season=SEASON, season_type="REG", week=1, game_id="G1", posteam="AAA", defteam="BBB",
                rush_attempt=0, pass_attempt=0, sack=0, qb_kneel=0, qb_spike=0, two_point_attempt=0,
                play_deleted=0, aborted_play=0, touchdown=0, rush_touchdown=0, pass_touchdown=0,
                complete_pass=0)
    base.update(kw)
    return base


def seed():
    plays = [
        # AAA drive 1: reaches red zone, scores a rushing TD
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=45, play_type="pass",
             pass_attempt=1, receiver_player_id="WR1", receiver_player_name="Wr One"),
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=15, play_type="run",
             rush_attempt=1, rusher_player_id="RB1", rusher_player_name="Rb One"),
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=8, play_type="pass",
             pass_attempt=1, receiver_player_id="TE1", receiver_player_name="Te One"),
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=8, play_type="pass",
             pass_attempt=1, sack=1),  # sack: not a target
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=3, play_type="run",
             rush_attempt=1, rusher_player_id="RB1", rusher_player_name="Rb One",
             touchdown=1, rush_touchdown=1, td_team="AAA"),
        play(fixed_drive=1, fixed_drive_result="Touchdown", yardline_100=2, play_type="run",
             rush_attempt=1, two_point_attempt=1, rusher_player_id="RB1"),  # 2pt: excluded
        # AAA drive 2: never reaches red zone
        play(fixed_drive=2, fixed_drive_result="Punt", yardline_100=70, play_type="run",
             rush_attempt=1, rusher_player_id="RB1"),
        # AAA drive 3: field goal from the red zone, includes a nullified play
        play(fixed_drive=3, fixed_drive_result="Field goal", yardline_100=18, play_type="no_play"),
        play(fixed_drive=3, fixed_drive_result="Field goal", yardline_100=12, play_type="pass",
             pass_attempt=1, receiver_player_id="WR1", receiver_player_name="Wr One"),
        # BBB drive 4: one red zone run, then turnover
        play(fixed_drive=4, fixed_drive_result="Turnover", posteam="BBB", defteam="AAA", yardline_100=19,
             play_type="run", rush_attempt=1, rusher_player_id="RB2", rusher_player_name="Rb Two"),
    ]
    db.replace_season("pbp", SEASON, pd.DataFrame(plays))

    def pw(pid, pos, team, opp, **stats):
        row = {c: 0 for c in PLAYER_WEEK_COLUMNS}
        row.update(player_id=pid, player_display_name=pid, position=pos, season=SEASON, week=1,
                   season_type="REG", game_id="G1", team=team, opponent_team=opp, **stats)
        return row

    db.replace_season("player_week", SEASON, pd.DataFrame([
        pw("RB1", "RB", "AAA", "BBB", carries=20, rushing_yards=100, rushing_tds=1, targets=3, receptions=2,
           receiving_yards=10),
        pw("WR1", "WR", "AAA", "BBB", receptions=5, receiving_yards=60),
        pw("TE1", "TE", "AAA", "BBB"),
        pw("RB2", "RB", "BBB", "AAA", rushing_yards=40, rushing_fumbles_lost=1),
        pw("NEW1", "WR", "BBB", "AAA", targets=6, receptions=4, receiving_yards=50, receiving_tds=1),  # traded to AAA before week 2
    ]))
    db.replace_season("yahoo_fpa", SEASON, pd.DataFrame([
        {"season": SEASON, "pos": "RB", "mode": "average", "team": t, "rank": rank, "pts_against": pts,
         "stats": "{}", "fetched_at": pd.Timestamp("2099-01-01")}
        for t, rank, pts in (("BBB", 1, 18.0), ("AAA", 2, 2.0))
    ]))
    # Week 2 availability: AAA's WR1 is Out, RB1 Questionable; BBB's only RB is on reserve/IR.
    inj = {c: None for c in INJURY_COLUMNS}
    db.replace_season("injuries", SEASON, pd.DataFrame([
        {**inj, "season": SEASON, "game_type": "REG", "team": "AAA", "week": 2, "gsis_id": "WR1", "position": "WR",
         "full_name": "Wr One", "report_status": "Out", "report_primary_injury": "Hamstring",
         "practice_status": "Did Not Participate In Practice"},
        {**inj, "season": SEASON, "game_type": "REG", "team": "AAA", "week": 2, "gsis_id": "RB1", "position": "RB",
         "full_name": "Rb One", "report_status": "Questionable", "report_primary_injury": "Ankle",
         "practice_status": "Limited Participation in Practice"},
    ]))
    db.replace_season("rosters", SEASON, pd.DataFrame([
        {"season": SEASON, "week": 2, "game_type": "REG", "team": t, "gsis_id": pid, "full_name": pid,
         "position": pos, "status": st, "status_description_abbr": None}
        for t, pid, pos, st in (("AAA", "RB1", "RB", "ACT"), ("AAA", "WR1", "WR", "ACT"),
                                ("AAA", "TE1", "TE", "ACT"), ("AAA", "NEW1", "WR", "ACT"),
                                ("BBB", "RB2", "RB", "RES"))
    ]))
    sched = {c: None for c in SCHEDULE_COLUMNS}
    db.replace_season("schedule", SEASON, pd.DataFrame([
        {**sched, "game_id": "G1", "season": SEASON, "game_type": "REG", "week": 1,
         "home_team": "AAA", "away_team": "BBB", "home_score": 7, "away_score": 0},
        {**sched, "game_id": "G2", "season": SEASON, "game_type": "REG", "week": 2,
         "home_team": "BBB", "away_team": "AAA", "spread_line": 3.0, "total_line": 45.0,
         "home_moneyline": -150, "away_moneyline": 130},
    ]))
