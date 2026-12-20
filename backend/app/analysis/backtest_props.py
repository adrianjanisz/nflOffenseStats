"""Backtest of Best Unders / Best Overs: do picks finish under / over their own average more often than the rest?

Free historical prop lines don't exist, so the player's per-game average before the game stands in for the line
(books set lines close to it). Stats skew right (a few big games pull the average up), so an ordinary matchup
finishes under its average about 57% of the time and over it about 43%: compare picks with that baseline, not 50%.

Each week is rebuilt exactly as the app would have shown it before kickoff: stats from earlier weeks only, the
injury report and roster of that week, and the same key players. A player who then didn't play is left out (a
sportsbook would void the bet).

CLI:  python -m app.analysis.backtest_props --season 2025 [--side under|over] [--first-week 5] [--last-week 18]
"""
import argparse

import pandas as pd

from .. import db
from . import props
from .headtohead import games_for_week

# Box-score column for each stat a matchup row rates
STAT_COL = {"Passing yards": "passing_yards", "Rushing yards": "rushing_yards",
            "Receiving yards": "receiving_yards", "Receptions": "receptions"}
TOP_N = 10  # per week: the top of the list under each sort order


def collect(season: int, first_week: int = 5, last_week: int | None = None) -> pd.DataFrame:
    """One row per key player, stat and game played, with what he actually did (for either side)."""
    played = db.query_df("SELECT DISTINCT week FROM schedule WHERE season = ? AND game_type = 'REG' "
                         "AND home_score IS NOT NULL ORDER BY week", [season])["week"].tolist()
    weeks = [w for w in played if w >= max(first_week, 2) and (last_week is None or w <= last_week)]
    out = []
    for week in weeks:
        games = [g for g in games_for_week(season, week) if g["home_score"] is not None]
        T = props._tables(season, week - 1)
        actual = db.query_df(
            "SELECT player_id, passing_yards, rushing_yards, receiving_yards, receptions FROM player_week "
            "WHERE season = ? AND week = ? AND season_type = 'REG'", [season, week]).set_index("player_id")
        for m in props._week_matchups(season, week, games, T, live=False):
            if m["player_id"] not in actual.index:
                continue  # didn't play: the bet would be void
            value = actual.loc[m["player_id"], STAT_COL[m["stat"]]]
            value = float(value.iloc[0] if isinstance(value, pd.Series) else value)
            out.append({"season": season, "week": week, "player_id": m["player_id"], "player_name": m["player_name"],
                        "position": m["position"], "stat": m["stat"], "opp": m["opp"], "avg": m["avg"],
                        "def_rank": m["def_rank"], "n_teams": len(T["def"]), "def_z": m["def_z"],
                        "vs_avg": m["vs_avg"], "actual": value})
    return pd.DataFrame(out)


def _rate(rows: pd.DataFrame) -> dict:
    if rows.empty:
        return {"n": 0, "hit_rate": None, "actual_vs_avg": None}
    return {"n": int(len(rows)), "hit_rate": round(float(rows["hit"].mean()), 3),
            "actual_vs_avg": round(float((rows["actual"] / rows["avg"]).mean()), 3)}


def summarize(df: pd.DataFrame, side: str = "under") -> dict:
    """Hit rate (finished under / over his average) and actual / average for picks vs everyone else.

    Only stats a line would exist for count (PICK_MIN_AVG, minus PICK_SKIP for this side).
    """
    empty = _rate(pd.DataFrame())
    if df.empty:
        return {"picks": empty, "baseline": empty, "by_rank": {}, "by_stat": {}, "top_by_z": empty, "top_by_pct": empty}
    rows = [r._asdict() for r in df.itertuples(index=False)]
    e = df[[r["avg"] >= props.PICK_MIN_AVG.get((r["position"], r["stat"]), float("inf"))
            and (r["position"], r["stat"]) not in props.PICK_SKIP[side] for r in rows]].copy()
    e["flagged"] = [props._is_pick(r, side, r["n_teams"]) for r in (x._asdict() for x in e.itertuples(index=False))]
    e["hit"] = e["actual"] < e["avg"] if side == "under" else e["actual"] > e["avg"]
    picks = e[e["flagged"]]
    buckets = pd.cut(e["def_rank"], [0, 5, 10, 22, 27, 32], labels=["1-5", "6-10", "11-22", "23-27", "28-32"])
    asc = side == "under"   # unders: most negative first; overs: most positive first
    top = lambda col: (picks.sort_values(["season", "week", col], ascending=[True, True, asc])  # noqa: E731
                       .groupby(["season", "week"]).head(TOP_N))
    return {
        "picks": _rate(picks),
        "baseline": _rate(e[~e["flagged"]]),
        "by_rank": {str(b): _rate(e[buckets == b]) for b in buckets.cat.categories},
        "by_stat": {f"{p} {s}": _rate(g) for (p, s), g in picks.groupby(["position", "stat"])},
        "top_by_z": _rate(top("def_z")),      # standard deviations from the NFL average
        "top_by_pct": _rate(top("vs_avg")),   # % from the NFL average (the order the app uses)
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--side", choices=["under", "over"], default="under")
    p.add_argument("--first-week", type=int, default=5)
    p.add_argument("--last-week", type=int)
    a = p.parse_args()
    s = summarize(collect(a.season, a.first_week, a.last_week), a.side)
    line = lambda name, r: print(f"  {name:<22} n={r['n']:<5} {a.side} {r['hit_rate']}  actual/avg {r['actual_vs_avg']}")  # noqa: E731
    print(f"Best {a.side.capitalize()}s, season {a.season}, weeks {a.first_week}+")
    line("picks", s["picks"])
    line("everyone else", s["baseline"])
    print("By defense rank for the stat (1 = allows the most):")
    for k, r in s["by_rank"].items():
        line(k, r)
    print(f"Top {TOP_N} picks per week:")
    line("sorted by % (app)", s["top_by_pct"])
    line("sorted by z", s["top_by_z"])
    print("Picks by stat:")
    for k, r in s["by_stat"].items():
        line(k, r)


if __name__ == "__main__":
    main()
