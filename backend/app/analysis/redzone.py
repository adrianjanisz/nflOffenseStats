"""Red zone metrics from nflverse play-by-play.

Red zone = snap with the ball at the opponent's 20 or closer (yardline_100 <= 20).
- RZ drive: a drive with at least one snap in the red zone.
- RZAtt:   red zone rush attempts (includes QB scrambles).
- RZTar:   red zone targets (pass attempts with a listed receiver; sacks excluded).
Kneels, spikes, 2-point tries and penalty-nullified plays are excluded.
"""
import pandas as pd

from .. import db
from .common import positions, team_games

POSITIONS = ["QB", "RB", "WR", "TE"]
PLAYER_COLUMNS = ["team", "player_id", "player_name", "rz_att", "rz_rush_td", "rz_tar", "rz_rec", "rz_rec_td",
                  "position", "rz_opps", "rz_opp_share"]
SNAP_TYPES = ("run", "pass", "field_goal", "punt", "qb_kneel", "qb_spike")


def _plays(season: int, through_week: int | None, last_n: int | None, side: str) -> pd.DataFrame:
    """Plays in each team's game window. side='offense' groups by posteam, 'defense' by defteam."""
    games = team_games(season, through_week, last_n)
    if games.empty:
        return pd.DataFrame()
    pbp = db.query_df("SELECT * FROM pbp WHERE season = ? AND season_type = 'REG'", [season])
    key = "posteam" if side == "offense" else "defteam"
    pbp = pbp[pbp[key].notna()].copy()
    pbp["team"] = pbp[key]
    return pbp.merge(games[["team", "game_id"]], on=["team", "game_id"])


def _rz_opportunities(plays: pd.DataFrame, pos: pd.Series) -> pd.DataFrame:
    """Valid red zone rush/pass plays with flags and player positions."""
    f = lambda c: plays[c].fillna(0).astype(int)  # noqa: E731
    rz = plays[
        (plays["yardline_100"] <= 20)
        & plays["play_type"].isin(["run", "pass"])
        & (f("play_deleted") == 0) & (f("aborted_play") == 0)
        & (f("qb_kneel") == 0) & (f("qb_spike") == 0) & (f("two_point_attempt") == 0)
    ].copy()
    g = lambda c: rz[c].fillna(0).astype(int)  # noqa: E731
    rz["is_rush"] = g("rush_attempt") == 1
    rz["is_pass"] = (g("pass_attempt") == 1) & (g("sack") == 0)
    rz["is_target"] = rz["is_pass"] & rz["receiver_player_id"].notna()
    rz["rusher_pos"] = rz["rusher_player_id"].map(pos).astype(object).fillna("OTHER")
    rz["receiver_pos"] = rz["receiver_player_id"].map(pos).astype(object).fillna("OTHER")
    rz["is_td"] = (g("touchdown") == 1) & (rz["td_team"] == rz["posteam"])
    return rz


def team_redzone(season: int, side: str = "offense", through_week: int | None = None,
                 last_n: int | None = None) -> pd.DataFrame:
    """One row per team. For side='defense' the numbers are what the defense allowed."""
    plays = _plays(season, through_week, last_n, side)
    if plays.empty:
        return pd.DataFrame()
    pos = positions(season)

    games = plays.groupby("team")["game_id"].nunique().rename("games")

    snaps = plays[plays["play_type"].isin(SNAP_TYPES) & (plays["fixed_drive"].notna())]
    drives = (snaps.assign(in_rz=snaps["yardline_100"] <= 20)
              .groupby(["team", "game_id", "fixed_drive"])
              .agg(in_rz=("in_rz", "max"), result=("fixed_drive_result", "first")))
    rz_drives = drives[drives["in_rz"]]
    drive_stats = rz_drives.groupby("team").agg(
        rz_drives=("in_rz", "size"),
        rz_td_drives=("result", lambda r: int((r == "Touchdown").sum())),
    )

    rz = _rz_opportunities(plays, pos)
    agg = rz.groupby("team").agg(
        rz_plays=("is_rush", "size"),
        rz_att=("is_rush", "sum"),
        rz_pass_att=("is_pass", "sum"),
        rz_tar=("is_target", "sum"),
        rz_tds=("is_td", "sum"),
    )
    att_by_pos = (rz[rz["is_rush"]].groupby(["team", "rusher_pos"]).size()
                  .unstack(fill_value=0).reindex(columns=POSITIONS, fill_value=0).add_prefix("rz_att_"))
    tar_by_pos = (rz[rz["is_target"]].groupby(["team", "receiver_pos"]).size()
                  .unstack(fill_value=0).reindex(columns=POSITIONS, fill_value=0).add_prefix("rz_tar_"))

    out = pd.concat([games, drive_stats, agg, att_by_pos, tar_by_pos], axis=1).fillna(0)
    count_cols = [c for c in out.columns if c != "games"]
    out[count_cols] = out[count_cols].astype(int)
    out["rz_td_pct"] = (out["rz_td_drives"] / out["rz_drives"].where(out["rz_drives"] > 0)).round(3)
    for c in ["rz_drives", "rz_att", "rz_tar", "rz_pass_att"] + list(att_by_pos.columns) + list(tar_by_pos.columns):
        out[f"{c}_pg"] = (out[c] / out["games"]).round(2)
    out = out.reset_index().rename(columns={"index": "team"})
    return out.sort_values("rz_drives_pg", ascending=False).reset_index(drop=True)


def position_rz_opps(df: pd.DataFrame, pos: str) -> pd.Series:
    """Red zone opportunities per game for a fantasy position (from team_redzone output)."""
    if pos == "QB":
        return df["rz_pass_att_pg"] + df["rz_att_QB_pg"]
    if pos == "RB":
        return df["rz_att_RB_pg"] + df["rz_tar_RB_pg"]
    return df[f"rz_tar_{pos}_pg"]


def player_redzone(season: int, team: str | None = None, through_week: int | None = None,
                   last_n: int | None = None) -> pd.DataFrame:
    """Per-player RZAtt / RZTar and share of their team's red zone opportunities."""
    plays = _plays(season, through_week, last_n, "offense")
    if plays.empty:
        return pd.DataFrame()
    if team:
        plays = plays[plays["team"] == team]
    pos = positions(season)
    rz = _rz_opportunities(plays, pos)

    # Group by player ID only: play-by-play spells names differently on runs and catches
    # (e.g. "Bi.Robinson" vs "B.Robinson"), which used to split one player into two rows.
    rush = rz[rz["is_rush"]].groupby(["team", "rusher_player_id"]).agg(
        rush_name=("rusher_player_name", "first"),
        rz_att=("is_rush", "size"),
        rz_rush_td=("rush_touchdown", lambda s: int(s.fillna(0).sum())))
    rush.index.names = ["team", "player_id"]
    tar = rz[rz["is_target"]].groupby(["team", "receiver_player_id"]).agg(
        rec_name=("receiver_player_name", "first"),
        rz_tar=("is_target", "size"),
        rz_rec=("complete_pass", lambda s: int(s.fillna(0).sum())),
        rz_rec_td=("pass_touchdown", lambda s: int(s.fillna(0).sum())))
    tar.index.names = ["team", "player_id"]

    out = rush.join(tar, how="outer").reset_index()
    if out.empty:  # e.g. a team with no red zone plays in the window
        return pd.DataFrame(columns=PLAYER_COLUMNS)
    out["player_name"] = out["rush_name"].fillna(out["rec_name"])
    counts = ["rz_att", "rz_rush_td", "rz_tar", "rz_rec", "rz_rec_td"]
    out[counts] = out[counts].fillna(0).astype(int)
    out["position"] = out["player_id"].map(pos).astype(object).fillna("OTHER")
    out["rz_opps"] = out["rz_att"] + out["rz_tar"]
    team_opps = out.groupby("team")["rz_opps"].sum()
    out["rz_opp_share"] = (out["rz_opps"] / out["team"].map(team_opps)).round(3)
    return out.sort_values(["rz_opps", "rz_att"], ascending=False).reset_index(drop=True)[PLAYER_COLUMNS]
