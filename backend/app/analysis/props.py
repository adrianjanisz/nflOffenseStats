"""Player Props view: a matchup breakdown for one game, and the players it points to.

For each defense: what it allows (with NFL ranks), where the opposing QB and offense like to go, the run
game on both sides, and players whose usage lines up with a weakness ("good") or a strength ("tough").

Everything uses regular-season games before the selected week. Ranks: 1 = most / highest in the NFL.

Not available for free in-season, so not shown: coverage type (zone / MOFO), receiver alignment (slot /
outside / in-line) and run scheme (zone / gap). Stand-ins from play-by-play: where targets go (middle of
the field, deep = 15+ air yards) and where runs go (inside = middle or guard gap, outside = tackle or end).
"""
import numpy as np
import pandas as pd

from .. import db
from ..teams import name_key
from . import matchups, moneyline, tdscorers
from .common import positions, rank_desc, team_games
from .headtohead import games_for_week

REC_POSITIONS = ["RB", "WR", "TE"]
DEEP_AIR_YARDS = 15
GOOD_RANK, TOUGH_RANK = 10, 23      # top 10 most allowed = good matchup; bottom 10 = tough
# Key players: the starting QB, top 2 RBs (by carries + targets), top 3 WRs and top TE (by targets),
# each with at least this much per game. A stat is shown when the role is real enough for it.
KEY_MIN = {"RB": 5.0, "WR": 2.5, "TE": 2.0}
MIN_TARGETS = {"WR": 2.5, "TE": 2.0, "RB": 2.5}
# Best Unders / Best Overs: the same Tough / Good as Player Props (the 10 defenses allowing the least / most of
# that stat), and the player averages enough of it for a line to be worth betting (no unders on 2 rush yards a game).
# Stats not listed here (RB receptions) are only in Player Props.
PICK_MIN_AVG = {("QB", "Passing yards"): 150, ("QB", "Rushing yards"): 15, ("RB", "Rushing yards"): 40,
                ("RB", "Receiving yards"): 15, ("WR", "Receiving yards"): 35, ("TE", "Receiving yards"): 30,
                ("WR", "Receptions"): 3, ("TE", "Receptions"): 3}
# Left out after the backtest (backtest_props.py): QB rushing picks did no better than other stats as unders
# (58%) and much worse as overs (27% went over): a few long scrambles inflate the average.
PICK_SKIP = {"under": {("QB", "Rushing yards")}, "over": {("QB", "Rushing yards")}}


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _rank_words(rank: int, n: int, many: str = "most", few: str = "fewest") -> str:
    """Rank 1 = most. '4th fewest' reads better than '29th most'."""
    if rank <= n / 2:
        return f"{'' if rank == 1 else _ordinal(rank) + ' '}{many}"
    back = n + 1 - rank
    return f"{'' if back == 1 else _ordinal(back) + ' '}{few}"


def _line(label: str, value: float, rank, n: int, fmt: str = "{:.1f}", words=("most", "fewest"),
          more_is_good: bool = True) -> dict:
    """One bullet (None if there's no data). tone: 'good' = favourable for the offense's players, 'tough' = not."""
    if pd.isna(value) or pd.isna(rank) or not np.isfinite(value):
        return None
    rank = min(int(rank), n)
    tone = "neutral"
    if rank <= GOOD_RANK:
        tone = "good" if more_is_good else "tough"
    elif rank >= TOUGH_RANK - (32 - n):
        tone = "tough" if more_is_good else "good"
    text = f"{_rank_words(rank, n, *words).capitalize()} {label} ({fmt.format(value)})"
    return {"text": text, "rank": rank, "value": round(float(value), 3), "tone": tone}


def _tables(season: int, through: int) -> dict:
    """League-wide per-team tables (offense and defense) used for values and ranks."""
    games = team_games(season, through)
    n_games = games.groupby("team").size()
    pos = positions(season)

    pw = db.query_df("SELECT * FROM player_week WHERE season = ? AND season_type = 'REG' AND week <= ?",
                     [season, through])
    num = ["attempts", "passing_yards", "targets", "receptions", "receiving_yards", "carries", "rushing_yards"]
    pw[num] = pw[num].fillna(0)

    def per_game(key):
        t = pd.DataFrame(index=n_games.index)
        g = pw.groupby(key)
        t["pass_att"] = g["attempts"].sum()
        t["pass_yds"] = g["passing_yards"].sum()
        t["targets"] = g["targets"].sum()
        t["rush_att"] = g["carries"].sum()      # official rushing totals (what box scores show)
        t["rush_yds"] = g["rushing_yards"].sum()
        gq = pw[pw["position"] == "QB"].groupby(key)   # QB runs: designed runs and scrambles
        t["qb_rush_att"] = gq["carries"].sum()
        t["qb_rush_yds"] = gq["rushing_yards"].sum()
        for p in REC_POSITIONS:
            gp = pw[pw["position"] == p].groupby(key)
            t[f"rec_{p}"] = gp["receptions"].sum()
            t[f"rec_yds_{p}"] = gp["receiving_yards"].sum()
            t[f"tgt_{p}"] = gp["targets"].sum()
        t = t.fillna(0).div(n_games, axis=0)
        for p in REC_POSITIONS:
            t[f"tgt_rate_{p}"] = t[f"tgt_{p}"] / t["targets"].where(t["targets"] > 0)
        t["ypc"] = t["rush_yds"] / t["rush_att"].where(t["rush_att"] > 0)
        return t

    off, dfn = per_game("team"), per_game("opponent_team")

    pbp = db.query_df("SELECT * FROM pbp WHERE season = ? AND season_type = 'REG' AND week <= ?", [season, through])
    for c in ["pass_location", "air_yards", "run_location", "run_gap", "success", "yards_gained"]:
        if c not in pbp:
            pbp[c] = np.nan
    z = lambda c: pbp[c].fillna(0).astype(int)  # noqa: E731
    live = (z("play_deleted") == 0) & (z("two_point_attempt") == 0) & pbp["posteam"].notna()
    runs = pbp[live & (z("rush_attempt") == 1) & (z("qb_kneel") == 0) & pbp["yards_gained"].notna()].copy()
    runs["inside"] = (runs["run_location"] == "middle") | (runs["run_gap"] == "guard")
    tgts = pbp[live & (z("pass_attempt") == 1) & (z("sack") == 0) & pbp["receiver_player_id"].notna()].copy()
    tgts["middle"] = tgts["pass_location"] == "middle"
    tgts["deep"] = tgts["air_yards"] >= DEEP_AIR_YARDS
    tgts["pos"] = tgts["receiver_player_id"].map(pos)
    sacks = pbp[live & (z("sack") == 1)]

    for t, key in ((off, "posteam"), (dfn, "defteam")):
        r = runs.groupby(key)
        t["rush_success"] = r["success"].mean()
        t["inside_rate"] = r["inside"].mean()
        t["ypc_inside"] = runs[runs["inside"]].groupby(key)["yards_gained"].mean()
        t["ypc_outside"] = runs[~runs["inside"]].groupby(key)["yards_gained"].mean()
        g = tgts.groupby(key)
        t["middle_rate"] = g["middle"].mean()
        t["deep_rate"] = g["deep"].mean()
        t["sacks"] = sacks.groupby(key).size().reindex(t.index, fill_value=0) / n_games

    rz_off, rz_def = matchups.redzone_tables(season, through + 1)
    if not rz_def.empty:
        dfn["rz_td_pct"] = rz_def.set_index("team")["rz_td_pct"]
        off["rz_td_pct"] = rz_off.set_index("team")["rz_td_pct"]

    def ranks(t):  # 1 = most; a team with no data for a stat gets a neutral middle rank
        return t.apply(rank_desc).astype(float).fillna((len(t) + 1) // 2).astype(int)

    return {"off": off, "def": dfn, "off_rank": ranks(off), "def_rank": ranks(dfn),
            "pw": pw, "tgts": tgts, "n_games": n_games, "pos": pos}


def _defense_sections(team: str, T: dict) -> dict:
    d, r, n = T["def"].loc[team], T["def_rank"].loc[team], len(T["def"])
    L = lambda label, col, **kw: _line(label, d[col], r[col], n, **kw)  # noqa: E731
    pct = "{:.1%}"
    outliers = [L("pass attempts allowed", "pass_att"), L("pass yards allowed", "pass_yds")]
    for p in REC_POSITIONS:
        outliers += [L(f"{p} receptions allowed", f"rec_{p}"), L(f"{p} receiving yards allowed", f"rec_yds_{p}")]
    if "rz_td_pct" in d and pd.notna(d.get("rz_td_pct")):
        outliers.append(L("red zone drive TD rate allowed", "rz_td_pct", fmt=pct, words=("highest", "lowest")))
    outliers.append(L("sacks per game", "sacks", more_is_good=False))

    hl = ("highest", "lowest")
    targets = [L(f"{p} target rate allowed", f"tgt_rate_{p}", fmt=pct, words=hl) for p in REC_POSITIONS]
    targets += [L("rate of targets over the middle allowed", "middle_rate", fmt=pct, words=hl),
                L("rate of deep targets (15+ air yards) allowed", "deep_rate", fmt=pct, words=hl)]

    run = [L("rush yards per game allowed", "rush_yds"),
           L("QB rush yards per game allowed", "qb_rush_yds"),
           L("yards per carry allowed", "ypc", fmt="{:.2f}", words=hl),
           L("rush success rate allowed", "rush_success", fmt=pct, words=hl),
           L("yards per carry allowed on inside runs", "ypc_inside", fmt="{:.2f}", words=hl),
           L("yards per carry allowed on outside runs", "ypc_outside", fmt="{:.2f}", words=hl)]
    keep = lambda lines: [x for x in lines if x]  # noqa: E731
    return {"outliers": keep(outliers), "targets": keep(targets), "run": keep(run)}


def _offense_run(team: str, T: dict) -> list[dict]:
    o, r, n = T["off"].loc[team], T["off_rank"].loc[team], len(T["off"])
    L = lambda label, col, **kw: _line(label, o[col], r[col], n, **kw)  # noqa: E731
    hl = ("highest", "lowest")
    lines = [L("rush attempts per game", "rush_att"), L("rush yards per game", "rush_yds"),
             L("yards per carry", "ypc", fmt="{:.2f}", words=hl),
             L("rush success rate", "rush_success", fmt="{:.1%}", words=hl),
             L("rate of inside runs", "inside_rate", fmt="{:.1%}", words=hl),
             L("sacks allowed per game", "sacks", more_is_good=False)]
    return [x for x in lines if x]


def _qb_block(season: int, week: int, team: str, live: bool, T: dict) -> dict | None:
    """The starting QB and where his throws go, ranked against the 32 team offenses."""
    qb = moneyline._starting_qb(season, week, team, live)
    if not qb:
        return None
    qbs = T["pw"][T["pw"]["position"] == "QB"].drop_duplicates("player_id")
    match = qbs[qbs["player_display_name"].map(name_key) == name_key(qb["name"])]
    lines, rush_lines, attempts = [], [], 0
    n = len(T["off"])

    def vs_league(label, value, col, fmt="{:.1%}", words=("highest", "lowest")):
        rank = int((T["off"][col] > value).sum()) + 1
        return _line(label, value, rank, n, fmt=fmt, words=words)

    if not match.empty:
        runs = T["pw"][T["pw"]["player_id"] == match.iloc[0]["player_id"]]
        if runs["game_id"].nunique() >= 2:  # ranked against each team's QB rushing per game
            g = runs["game_id"].nunique()
            rush_lines.append(vs_league("QB rush yards per game", runs["rushing_yards"].sum() / g, "qb_rush_yds",
                                   fmt="{:.1f}", words=("most", "fewest")))
            rush_lines.append(vs_league("QB rush attempts per game", runs["carries"].sum() / g, "qb_rush_att",
                                   fmt="{:.1f}", words=("most", "fewest")))
        throws = T["tgts"][T["tgts"]["passer_player_id"] == match.iloc[0]["player_id"]]
        attempts = len(throws)
        if attempts >= 30:
            for p in REC_POSITIONS:
                lines.append(vs_league(f"{p} target rate", (throws["pos"] == p).mean(), f"tgt_rate_{p}"))
            lines.append(vs_league("rate of throws over the middle", throws["middle"].mean(), "middle_rate"))
            lines.append(vs_league("rate of deep throws (15+ air yards)", throws["deep"].mean(), "deep_rate"))
    return {**qb, "throws": attempts, "lines": [x for x in lines + rush_lines if x]}


def _players(season: int, week: int, team: str, live: bool, T: dict) -> pd.DataFrame:
    """Available skill players on the team with per-game usage (games with any team this season count)."""
    pw = T["pw"][T["pw"]["position"].isin(["QB", *REC_POSITIONS])]
    roster_ids, info = tdscorers._availability(season, week, team)
    if roster_ids is not None:
        rows = pw[pw["player_id"].isin(roster_ids)]
    else:
        latest = pw[pw["team"] == team]
        rows = latest[latest["player_id"].isin(set(latest.loc[latest["week"] == latest["week"].max(), "player_id"]))]
    if rows.empty:
        return pd.DataFrame()
    rows = rows.sort_values("week")
    per = rows.groupby("player_id").agg(
        player_name=("player_display_name", "last"), position=("position", "last"), games=("game_id", "nunique"),
        targets=("targets", "sum"), receptions=("receptions", "sum"), rec_yds=("receiving_yards", "sum"),
        carries=("carries", "sum"), rush_yds=("rushing_yards", "sum"),
        pass_att=("attempts", "sum"), pass_yds=("passing_yards", "sum"))
    for c in ["targets", "receptions", "rec_yds", "carries", "rush_yds", "pass_att", "pass_yds"]:
        per[f"{c}_pg"] = per[c] / per["games"]
    t = T["tgts"][T["tgts"]["receiver_player_id"].isin(per.index)].groupby("receiver_player_id")
    per["middle_rate"], per["deep_rate"] = t["middle"].mean(), t["deep"].mean()
    if live:
        tdscorers._apply_sleeper(season, team, per, info)
    per["status"] = [info.get(pid, {}).get("status") for pid in per.index]
    per["injury"] = [info.get(pid, {}).get("injury") for pid in per.index]
    return per[~per["status"].isin(tdscorers.UNAVAILABLE)]


def _key_players(players: pd.DataFrame, qb_name: str | None) -> pd.DataFrame:
    """The players people bet on: starting QB, top 2 RBs, top 3 WRs and top TE (each with a real role)."""
    if players.empty:
        return players
    p = players.assign(touches_pg=players["carries_pg"] + players["targets_pg"])
    picks = []
    if qb_name:
        picks.append(p[(p["position"] == "QB") & (p["player_name"].map(name_key) == name_key(qb_name))].head(1))
    for pos, n, col in (("RB", 2, "touches_pg"), ("WR", 3, "targets_pg"), ("TE", 1, "targets_pg")):
        group = p[(p["position"] == pos) & (p[col] >= KEY_MIN[pos])]
        picks.append(group.sort_values(col, ascending=False).head(n))
    return pd.concat(picks) if picks else p.iloc[0:0]


def _matchups(players: pd.DataFrame, opp: str, qb_name: str | None, T: dict) -> list[dict]:
    """One row per key player and stat, labelled Good / Average / Tough by the opposing defense's NFL rank."""
    key = _key_players(players, qb_name)
    if key.empty:
        return []
    d, r, n = T["def"].loc[opp], T["def_rank"].loc[opp], len(T["def"])
    out = []

    def add(order, p, pid, stat, avg, col, reason, extra=""):
        rank = r[col]
        if pd.isna(rank) or pd.isna(avg):
            return
        rank = int(rank)
        lean = "good" if rank <= GOOD_RANK else "tough" if rank >= TOUGH_RANK - (32 - n) else "average"
        mean, sd = T["def"][col].mean(), T["def"][col].std()
        out.append({"player_id": pid, "player_name": p["player_name"], "position": p["position"],
                    "status": p["status"], "injury": p["injury"], "stat": stat, "avg": round(float(avg), 1),
                    "lean": lean, "def_rank": rank, "reason": reason + extra, "order": order,
                    # what the defense allows of this stat per game, and the NFL average
                    "def_allows": round(float(d[col]), 1), "league_avg": round(float(mean), 1),
                    # how unusual the defense is for this stat: standard deviations from the NFL average
                    # (comparable across stats, unlike a percentage: QB rushing varies far more than pass yards)
                    "def_z": round(float((d[col] - mean) / sd), 2) if sd > 0 else None})

    for order, (pid, p) in enumerate(key.iterrows()):
        pos = p["position"]
        if pos == "QB":
            add(order, p, pid, "Passing yards", p["pass_yds_pg"], "pass_yds",
                f"{p['pass_att_pg']:.1f} pass attempts a game. {opp} allows the {_rank_words(int(r['pass_yds']), n)} "
                f"pass yards ({d['pass_yds']:.1f} a game) on the {_rank_words(int(r['pass_att']), n)} attempts "
                f"({d['pass_att']:.1f}).")
            add(order, p, pid, "Rushing yards", p["rush_yds_pg"], "qb_rush_yds",
                f"{p['carries_pg']:.1f} rushes a game. {opp} allows the {_rank_words(int(r['qb_rush_yds']), n)} "
                f"QB rush yards ({d['qb_rush_yds']:.1f} a game) on the {_rank_words(int(r['qb_rush_att']), n)} "
                f"QB rush attempts ({d['qb_rush_att']:.1f}).")
            continue
        if pos == "RB" and p["carries_pg"] >= KEY_MIN["RB"]:
            add(order, p, pid, "Rushing yards", p["rush_yds_pg"], "rush_yds",
                f"{p['carries_pg']:.1f} carries a game. {opp} allows the {_rank_words(int(r['rush_yds']), n)} rush "
                f"yards ({d['rush_yds']:.1f} a game) and the {_rank_words(int(r['ypc']), n, 'highest', 'lowest')} "
                f"yards per carry ({d['ypc']:.2f}).")
        if p["targets_pg"] >= MIN_TARGETS[pos]:
            extra = ""
            if pd.notna(p["middle_rate"]) and p["middle_rate"] >= 0.30 and r["middle_rate"] <= GOOD_RANK:
                extra += (f" {p['middle_rate']:.0%} of his targets are over the middle, where {opp} allows the "
                          f"{_rank_words(int(r['middle_rate']), n, 'highest', 'lowest')} rate.")
            if pd.notna(p["deep_rate"]) and p["deep_rate"] >= 0.25 and r["deep_rate"] <= GOOD_RANK:
                extra += (f" {p['deep_rate']:.0%} of his targets are deep, where {opp} allows the "
                          f"{_rank_words(int(r['deep_rate']), n, 'highest', 'lowest')} rate.")
            base = f"{p['targets_pg']:.1f} targets a game. {opp} allows the "
            add(order, p, pid, "Receiving yards", p["rec_yds_pg"], f"rec_yds_{pos}",
                base + f"{_rank_words(int(r[f'rec_yds_{pos}']), n)} {pos} receiving yards "
                f"({d[f'rec_yds_{pos}']:.1f} a game).", extra)
            add(order, p, pid, "Receptions", p["receptions_pg"], f"rec_{pos}",
                base + f"{_rank_words(int(r[f'rec_{pos}']), n)} {pos} receptions ({d[f'rec_{pos}']:.1f} a game).")
    out.sort(key=lambda m: m["order"])  # player by player: QB, RBs, WRs, TE
    return out


def _notes(team: str, opp: str, rest, T: dict) -> list[str]:
    notes = []
    if rest is not None and not pd.isna(rest):
        if rest >= 13:
            notes.append(f"{team} is coming off a bye ({int(rest)} days of rest).")
        elif rest >= 9:
            notes.append(f"Mini-bye for {team} ({int(rest)} days of rest).")
        elif rest <= 5:
            notes.append(f"Short week for {team} ({int(rest)} days of rest).")
    o, orank = T["off"].loc[team], T["off_rank"].loc[team]
    d, drank = T["def"].loc[opp], T["def_rank"].loc[opp]
    n = len(T["off"])
    if orank["sacks"] <= 5 or (orank["sacks"] <= 10 and drank["sacks"] <= 10):
        notes.append(f"Pass rush spot for {opp}: {team} allows the {_rank_words(int(orank['sacks']), n)} sacks a game "
                     f"({o['sacks']:.1f}); {opp} gets {d['sacks']:.1f} ({_rank_words(int(drank['sacks']), n)}).")
    if orank["inside_rate"] <= 10 and drank["ypc_inside"] <= 10:
        notes.append(f"{team} runs inside at the {_rank_words(int(orank['inside_rate']), n, 'highest', 'lowest')} rate "
                     f"and {opp} allows {d['ypc_inside']:.2f} yards per carry there "
                     f"({_rank_words(int(drank['ypc_inside']), n, 'highest', 'lowest')}).")
    if orank["inside_rate"] >= 23 and drank["ypc_outside"] <= 10:
        notes.append(f"{team} runs outside more than most and {opp} allows {d['ypc_outside']:.2f} yards per carry there "
                     f"({_rank_words(int(drank['ypc_outside']), n, 'highest', 'lowest')}).")
    return notes


def _json_safe(x):
    """Replace NaN/inf with None and numpy numbers with plain ones, all the way down."""
    if isinstance(x, dict):
        return {k: _json_safe(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_json_safe(v) for v in x]
    if x is pd.NA:
        return None
    if isinstance(x, (float, np.floating)):
        return float(x) if np.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    return x


def game_props(season: int, week: int, game_id: str | None = None) -> dict:
    return _json_safe(_game_props(season, week, game_id))


def _game_props(season: int, week: int, game_id: str | None = None) -> dict:
    games = games_for_week(season, week)
    result = {"season": season, "week": week, "games": games, "game": None, "sides": []}
    if not games:
        return result
    default = next((g for g in games if g["home_score"] is None), games[0])
    game = next((g for g in games if g["game_id"] == game_id), default)
    result["game"] = game
    if week - 1 < 1:
        return result
    T = _tables(season, week - 1)
    live = week == matchups.current_week(season)[0]
    sched = matchups.schedule(season, week)
    row = sched[sched["game_id"] == game["game_id"]].iloc[0]
    rest = {game["away_team"]: row.get("away_rest"), game["home_team"]: row.get("home_rest")}

    # One section per defense, with the offense it faces (same order as the breakdown: away defense first)
    for dteam, oteam in ((game["away_team"], game["home_team"]), (game["home_team"], game["away_team"])):
        if dteam not in T["def"].index or oteam not in T["off"].index:
            continue
        qb = _qb_block(season, week, oteam, live, T)
        players = _players(season, week, oteam, live, T)
        result["sides"].append({
            "defense": dteam, "offense": oteam,
            **_defense_sections(dteam, T),
            "qb": qb,
            "offense_run": _offense_run(oteam, T),
            "notes": _notes(oteam, dteam, rest.get(oteam), T),
            "matchups": _matchups(players, dteam, qb["name"] if qb else None, T),
        })
    return result


def best_props(season: int, week: int, side: str) -> dict:
    return _json_safe(_best_props(season, week, side))


def _is_pick(m: dict, side: str, n_teams: int = 32) -> bool:
    """A Best Unders ("under") or Best Overs ("over") pick: the defense is one of the 10 that allow the least
    (under) or most (over) of this stat, and the player averages enough of it for a line."""
    key = (m["position"], m["stat"])
    if key in PICK_SKIP[side] or m["avg"] < PICK_MIN_AVG.get(key, float("inf")):
        return False
    return m["def_rank"] >= TOUGH_RANK - (32 - n_teams) if side == "under" else m["def_rank"] <= GOOD_RANK


def _week_matchups(season: int, week: int, games: list[dict], T: dict, live: bool) -> list[dict]:
    """Every key-player matchup row for these games (both offenses), with the game it belongs to."""
    rows = []
    for g in games:
        for oteam, dteam, home in ((g["away_team"], g["home_team"], False), (g["home_team"], g["away_team"], True)):
            if dteam not in T["def"].index or oteam not in T["off"].index:
                continue
            qb = moneyline._starting_qb(season, week, oteam, live)
            players = _players(season, week, oteam, live, T)
            for m in _matchups(players, dteam, qb["name"] if qb else None, T):
                gap = (m["def_allows"] - m["league_avg"]) / m["league_avg"] if m["league_avg"] else None
                rows.append({**m, "team": oteam, "opp": dteam, "home": home, "game_id": g["game_id"],
                             "gameday": g["gameday"], "gametime": g["gametime"], "vs_avg": gap})
    return rows


def _best_props(season: int, week: int, side: str) -> dict:
    """Every key player this week with a Tough (side="under") or Good (side="over") matchup for one of his stats,
    the same ratings as Player Props: the defense is one of the 10 in the NFL that allow the least / most of that
    specific stat (for receiving: against his position), however good it is overall.

    Only stats the player averages a real amount of (PICK_MIN_AVG). Games already played are left out. Sorted by how
    far below / above the NFL average the defense is for that stat (vs_avg); in the unders backtest this beat
    sorting by standard deviations (def_z): top 10 a week went under 68.6% vs 64.9%.

    Backtest (backtest_props.py, 2025 and 2026 weeks 5+, the player's own average standing in for the line):
    unders went under 62.1% of the time (n=1442) vs 56.6% for every other key-player stat; overs went over 44.0%
    (n=1527) vs 39.2%. Most stats finish under the player's average (big games pull it up), hence under 50%.
    """
    if side not in PICK_SKIP:
        raise ValueError(f"side must be 'under' or 'over', not {side!r}")
    games = [g for g in games_for_week(season, week) if g["home_score"] is None]
    result = {"season": season, "week": week, "side": side, "games": len(games), "players": []}
    if not games or week - 1 < 1:
        return result
    T = _tables(season, week - 1)
    live = week == matchups.current_week(season)[0]
    rows = _week_matchups(season, week, games, T, live)
    sign = 1 if side == "under" else -1   # unders: furthest below average first; overs: furthest above
    result["players"] = sorted((m for m in rows if _is_pick(m, side, len(T["def"]))),
                               key=lambda m: (sign * (m["vs_avg"] or 0), sign * -m["def_rank"]))
    return result
