"""Anytime touchdown outlook for one game: who is most likely to score a rushing/receiving TD.

Model (every step uses only games before the selected week, in the chosen window):

1. Team expected TDs = red zone TDs + TDs from outside the red zone.
   - Red zone TDs = avg(team RZ drives/g, opponent RZ drives allowed/g)
                  x avg(team RZ TD%, opponent RZ TD% allowed).
   - Outside-RZ TDs = avg(team long TDs/g, opponent long TDs allowed/g).
   - If there is a Vegas line, blend 50/50 with the implied total converted to TDs
     (implied points x league offensive TDs per point), then scale both parts to match.
2. Each player's share:
   - Red zone part: carries and targets, each weighted by how often that kind of red zone play
     scores league-wide, then adjusted for how much the opponent funnels red zone work to the
     player's position compared with the league (pulled halfway toward neutral for small samples).
   - Outside-RZ part: share of the team's rushing + receiving yards (big-play ability).
   Shares are computed only among players who played in the team's latest game, so an injured
   player's work is redistributed to the players still on the field.
3. Player expected TDs = team RZ TDs x RZ share + team outside-RZ TDs x yards share.
   Chance to score = 1 - e^(-expected TDs)  (Poisson: at least one TD).

Passing TDs don't count for the quarterback; QBs can only score here by running.
"""
import numpy as np
import pandas as pd

from .. import db
from . import redzone
from .common import positions, team_games

POSITIONS = ["QB", "RB", "WR", "TE"]
FACTOR_SHRINK = 0.5  # how much of the opponent's position tendency to trust (0 = ignore, 1 = fully)


def _offense_tds(pbp: pd.DataFrame) -> pd.DataFrame:
    """Offensive rushing/receiving TD plays (no 2-pt tries, no nullified plays)."""
    z = lambda c: pbp[c].fillna(0).astype(int)  # noqa: E731
    tds = pbp[
        (z("touchdown") == 1) & (pbp["td_team"] == pbp["posteam"]) & pbp["play_type"].isin(["run", "pass"])
        & (z("two_point_attempt") == 0) & (z("play_deleted") == 0)
    ].copy()
    tds["in_rz"] = tds["yardline_100"] <= 20
    return tds


def _long_tds_per_game(tds: pd.DataFrame, games: pd.DataFrame, key: str) -> pd.Series:
    """Outside-red-zone TDs per game for each team (offense if key=posteam, allowed if defteam)."""
    g = games.rename(columns={"team": key})[[key, "game_id"]]
    n_games = g.groupby(key).size()
    long_tds = tds[~tds["in_rz"]].merge(g, on=[key, "game_id"]).groupby(key).size()
    return (long_tds.reindex(n_games.index, fill_value=0) / n_games)


def _league_rates(season: int, through: int) -> dict:
    """League-wide conversion rates used as weights."""
    plays = redzone._plays(season, through, None, "offense")
    rz = redzone._rz_opportunities(plays, positions(season))
    rush, tar = rz[rz["is_rush"]], rz[rz["is_target"]]
    rush_td = rush["rush_touchdown"].fillna(0).sum() / max(len(rush), 1)
    tar_td = tar["pass_touchdown"].fillna(0).sum() / max(len(tar), 1)

    sched = db.query_df(
        "SELECT home_score, away_score FROM schedule WHERE season = ? AND game_type = 'REG' "
        "AND week <= ? AND home_score IS NOT NULL", [season, through])
    points = float(sched["home_score"].sum() + sched["away_score"].sum())
    off_tds = len(_offense_tds(plays))
    return {
        "rz_rush_td_rate": float(rush_td),
        "rz_target_td_rate": float(tar_td),
        "tds_per_point": off_tds / points if points else None,
    }


def _position_factors(dfn_row: pd.Series, league: pd.DataFrame, rates: dict) -> dict:
    """How much more (or less) of its red zone scoring chances a defense gives each position vs the league."""
    def weighted(src, pos):
        return src[f"rz_att_{pos}"] * rates["rz_rush_td_rate"] + src[f"rz_tar_{pos}"] * rates["rz_target_td_rate"]

    opp_total = sum(weighted(dfn_row, p) for p in POSITIONS)
    lg = league[[f"rz_att_{p}" for p in POSITIONS] + [f"rz_tar_{p}" for p in POSITIONS]].sum()
    lg_total = sum(weighted(lg, p) for p in POSITIONS)
    factors = {}
    for p in POSITIONS:
        opp_share = weighted(dfn_row, p) / opp_total if opp_total else None
        lg_share = weighted(lg, p) / lg_total if lg_total else None
        raw = opp_share / lg_share if opp_share and lg_share else 1.0
        # Small samples swing a lot: pull halfway back toward neutral (1.0).
        factors[p] = float(1 + FACTOR_SHRINK * (raw - 1))
    return factors


def _avg(a, b):
    vals = [v for v in (a, b) if v is not None and not pd.isna(v)]
    return float(np.mean(vals)) if vals else 0.0


def game_td_outlook(season: int, week: int, sides: list[dict], last_n: int | None,
                    tables: tuple[pd.DataFrame, pd.DataFrame], top_n: int = 10) -> dict | None:
    """sides: [{"team", "opp", "implied_pts"}, ...] for the two teams in the game."""
    through = week - 1
    off, dfn = tables
    if through < 1 or off.empty:
        return None
    off_i, dfn_i = off.set_index("team"), dfn.set_index("team")
    rates = _league_rates(season, through)

    games = team_games(season, through, last_n)
    pbp = db.query_df("SELECT * FROM pbp WHERE season = ? AND season_type = 'REG' AND week <= ?",
                      [season, through])
    tds = _offense_tds(pbp)
    long_off = _long_tds_per_game(tds, games, "posteam")
    long_def = _long_tds_per_game(tds, games, "defteam")

    pw = db.query_df(
        "SELECT player_id, player_display_name, position, team, game_id, week, rushing_yards, receiving_yards, "
        "rushing_tds, receiving_tds FROM player_week WHERE season = ? AND season_type = 'REG' AND week <= ?",
        [season, through])

    teams_out, players_out = [], []
    for s in sides:
        team, opp = s["team"], s["opp"]
        if team not in off_i.index or opp not in dfn_i.index:
            continue
        o, d = off_i.loc[team], dfn_i.loc[opp]

        # 1. Team expected TDs
        rz_tds = _avg(o["rz_drives_pg"], d["rz_drives_pg"]) * _avg(o["rz_td_pct"], d["rz_td_pct"])
        long_tds = _avg(long_off.get(team), long_def.get(opp))
        stats_tds = rz_tds + long_tds
        team_tds = stats_tds
        if s.get("implied_pts") is not None and rates["tds_per_point"]:
            team_tds = 0.5 * stats_tds + 0.5 * s["implied_pts"] * rates["tds_per_point"]
        scale = team_tds / stats_tds if stats_tds else 0.0
        rz_tds, long_tds = rz_tds * scale, long_tds * scale
        teams_out.append({"team": team, "exp_tds": round(team_tds, 2),
                          "exp_rz_tds": round(rz_tds, 2), "exp_long_tds": round(long_tds, 2)})

        # 2. Player shares (players active in the team's latest game in the window)
        tgames = games[games["team"] == team]
        tpw = pw[(pw["team"] == team) & pw["game_id"].isin(tgames["game_id"]) & pw["position"].isin(POSITIONS)]
        if tpw.empty:
            continue
        latest = tpw["week"].max()
        active = set(tpw.loc[tpw["week"] == latest, "player_id"])
        tpw = tpw[tpw["player_id"].isin(active)]

        tpw = tpw.assign(
            yards=tpw["rushing_yards"].fillna(0) + tpw["receiving_yards"].fillna(0),
            tds=tpw["rushing_tds"].fillna(0) + tpw["receiving_tds"].fillna(0),
        ).sort_values("week")
        per = tpw.groupby("player_id").agg(
            player_name=("player_display_name", "last"), position=("position", "last"),
            yards=("yards", "sum"), tds=("tds", "sum"))

        rzp = redzone.player_redzone(season, team, through, last_n)
        rzp = rzp.set_index("player_id")[["rz_att", "rz_tar"]] if not rzp.empty else pd.DataFrame(columns=["rz_att", "rz_tar"])
        per = per.join(rzp, how="left").fillna({"rz_att": 0, "rz_tar": 0})

        factors = _position_factors(d, dfn, rates)
        per["rz_weight"] = ((per["rz_att"] * rates["rz_rush_td_rate"] + per["rz_tar"] * rates["rz_target_td_rate"])
                            * per["position"].map(factors).fillna(1.0))
        rz_total, yd_total = per["rz_weight"].sum(), per["yards"].clip(lower=0).sum()
        per["rz_share"] = per["rz_weight"] / rz_total if rz_total else 0.0
        per["yard_share"] = per["yards"].clip(lower=0) / yd_total if yd_total else 0.0

        # 3. Expected TDs and chance to score
        per["exp_tds"] = rz_tds * per["rz_share"] + long_tds * per["yard_share"]
        per["td_prob"] = 1 - np.exp(-per["exp_tds"])
        n_games = len(tgames)
        for pid, r in per.iterrows():
            players_out.append({
                "player_id": pid, "player_name": r["player_name"], "team": team, "opp": opp,
                "position": r["position"],
                "td_prob": round(float(r["td_prob"]), 3), "exp_tds": round(float(r["exp_tds"]), 3),
                "rz_att_pg": round(float(r["rz_att"]) / n_games, 2), "rz_tar_pg": round(float(r["rz_tar"]) / n_games, 2),
                "rz_share": round(float(r["rz_share"]), 3), "yard_share": round(float(r["yard_share"]), 3),
                "tds": int(r["tds"]), "games": n_games,
                "matchup_factor": round(factors.get(r["position"], 1.0), 2),
            })

    players_out.sort(key=lambda p: p["td_prob"], reverse=True)
    return {
        "teams": teams_out,
        "players": [p for p in players_out if p["td_prob"] > 0][:top_n],
        "league": {k: (round(v, 4) if v is not None else None) for k, v in rates.items()},
    }
