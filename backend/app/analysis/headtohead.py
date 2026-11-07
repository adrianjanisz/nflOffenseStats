"""Head-to-head view: everything for one game, each team's offense against the other's defense.

Like the matchups table, all stats come from games before the selected week.
"""
import numpy as np
import pandas as pd

from . import fpa, matchups, redzone, tdscorers
from .common import rank_desc

POSITIONS = ["QB", "RB", "WR", "TE"]

# (key, label, how to get it from a team_redzone table)
METRICS = [
    ("rz_drives_pg", "RZ drives/g", lambda d: d["rz_drives_pg"]),
    ("rz_td_pct", "RZ TD%", lambda d: d["rz_td_pct"]),
    ("rz_att_pg", "RZAtt/g (rushes)", lambda d: d["rz_att_pg"]),
    ("rz_tar_pg", "RZTar/g (targets)", lambda d: d["rz_tar_pg"]),
    ("qb_usage", "QB RZ att+rushes/g", lambda d: redzone.position_rz_opps(d, "QB")),
    ("rb_usage", "RB RZ carries+tgts/g", lambda d: redzone.position_rz_opps(d, "RB")),
    ("wr_usage", "WR RZ targets/g", lambda d: redzone.position_rz_opps(d, "WR")),
    ("te_usage", "TE RZ targets/g", lambda d: redzone.position_rz_opps(d, "TE")),
]


def _clean(v):
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA:
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return round(float(v), 3)
    return v


def _metric_table(df: pd.DataFrame) -> pd.DataFrame:
    """team -> value and league rank (1 = highest) for each metric."""
    out = pd.DataFrame({"team": df["team"]})
    for key, _, fn in METRICS:
        out[key] = fn(df).round(3).values
        out[f"{key}_rank"] = rank_desc(out[key]).values
    return out.set_index("team")


def games_for_week(season: int, week: int) -> list[dict]:
    s = matchups.schedule(season, week)
    cols = ["game_id", "away_team", "home_team", "gameday", "gametime", "away_score", "home_score"]
    return [{k: _clean(v) for k, v in r.items()} for r in s[cols].to_dict("records")] if not s.empty else []


def head_to_head(season: int, week: int, game_id: str | None = None, last_n: int | None = None,
                 recent_n: int = 4, n_players: int = 6) -> dict:
    games = games_for_week(season, week)
    result = {"season": season, "week": week, "games": games, "game": None, "sides": []}
    if not games:
        return result
    # Default: the first game of the week that hasn't been played yet.
    default = next((g for g in games if g["home_score"] is None), games[0])
    game = next((g for g in games if g["game_id"] == game_id), default)
    sched = matchups.schedule(season, week)
    g = sched[sched["game_id"] == game["game_id"]].iloc[0]
    result["game"] = {k: _clean(g[k]) for k in
                      ["game_id", "away_team", "home_team", "gameday", "gametime", "away_score", "home_score",
                       "spread_line", "total_line", "roof", "stadium"]}
    teams = [game["away_team"], game["home_team"]]

    tables = matchups.redzone_tables(season, week, last_n)
    off, dfn = tables
    off_m = _metric_table(off) if not off.empty else None
    def_m = _metric_table(dfn) if not dfn.empty else None

    # Position rows from the weekly matchup calculation, filtered to this game.
    pos_rows = {}
    for pos in POSITIONS:
        for r in matchups.matchups(season, week, pos, last_n, recent_n, tables=tables):
            if r["game_id"] == game["game_id"]:
                pos_rows[(r["team"], pos)] = r

    for team, opp in ((teams[0], teams[1]), (teams[1], teams[0])):
        base = pos_rows.get((team, "QB"), {})
        metrics = []
        for key, label, _ in METRICS:
            metrics.append({
                "key": key, "label": label,
                "off": _clean(off_m.at[team, key]) if off_m is not None and team in off_m.index else None,
                "off_rank": _clean(off_m.at[team, f"{key}_rank"]) if off_m is not None and team in off_m.index else None,
                "def": _clean(def_m.at[opp, key]) if def_m is not None and opp in def_m.index else None,
                "def_rank": _clean(def_m.at[opp, f"{key}_rank"]) if def_m is not None and opp in def_m.index else None,
            })
        positions = []
        for pos in POSITIONS:
            r = pos_rows.get((team, pos), {})
            positions.append({
                "pos": pos,
                "score": r.get("score"),
                "score_parts": r.get("score_parts"),
                "team_usage": r.get("team_pos_rz_opps_pg"),
                "opp_allowed": r.get("opp_pos_rz_opps_allowed_pg"),
                "opp_fpa_pg": r.get("opp_fpa_pg"),
                "opp_fpa_rank": r.get("opp_fpa_rank"),
                "opp_yahoo_pts_against": r.get("opp_yahoo_pts_against"),
                "opp_yahoo_rank": r.get("opp_yahoo_rank"),
            })
        players = []
        if week - 1 >= 1:
            p = redzone.player_redzone(season, team, week - 1, last_n).head(n_players)
            players = [{k: _clean(v) for k, v in row.items()} for row in p.to_dict("records")]
        result["sides"].append({
            "team": team, "opp": opp, "home": team == teams[1],
            "implied_pts": base.get("implied_pts"), "spread": base.get("spread"),
            "metrics": metrics, "positions": positions, "players": players,
        })

    result["td_outlook"] = tdscorers.game_td_outlook(season, week, result["sides"], last_n, tables)
    return result
