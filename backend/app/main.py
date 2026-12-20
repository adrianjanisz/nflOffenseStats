"""FastAPI app. Routes only read from DuckDB; ingest jobs fill it (on startup if stale, or via POST /api/refresh)."""
import logging
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from . import config, db
from .analysis import common, fpa, headtohead, matchups, moneyline, props, redzone
from .ingest import run_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

Pos = Literal["QB", "RB", "WR", "TE"]
YahooPos = Literal["QB", "RB", "WR", "TE", "K", "DEF"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.conn()
    if config.STARTUP_REFRESH and run_all.needs_refresh(config.DEFAULT_SEASON):
        logging.getLogger("startup").info("data is more than 12 hours old (or missing): refreshing in the background")
        run_all.start_background(config.DEFAULT_SEASON)
    yield
    db.close()


app = FastAPI(title="NFL Matchup Analyzer", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def records(df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    return df.replace({np.nan: None}).to_dict("records")


@app.get("/api/status")
def status(season: int = config.DEFAULT_SEASON):
    runs = db.query_df(
        """
        SELECT source,
               max(finished_at) FILTER (WHERE status = 'success') AS last_success,
               arg_max(status, finished_at) AS last_status,
               arg_max(error, finished_at) AS last_error
        FROM ingest_runs WHERE season = ? GROUP BY source ORDER BY source
        """,
        [season],
    )
    week, next_opens = matchups.current_week(season)
    return {
        "season": season,
        "default_season": config.DEFAULT_SEASON,
        "latest_week": common.latest_week(season),
        "next_week": matchups.next_week(season),
        # The only week the app offers; the following week opens on Tuesday.
        "current_week": week,
        "next_week_opens": next_opens.isoformat() if next_opens else None,
        "ingest_running": run_all.is_running(),
        "sources": records(runs.astype({"last_success": str})) if not runs.empty else [],
    }


@app.post("/api/refresh")
def refresh(background: BackgroundTasks, season: int = config.DEFAULT_SEASON, sources: str | None = None):
    """Run ingest jobs in the background. `sources` limits it, e.g. sources=sleeper for a quick injury update."""
    if run_all.is_running():
        raise HTTPException(409, "Ingest already running")
    only = [s.strip() for s in sources.split(",")] if sources else None
    unknown = [s for s in only or [] if s not in run_all.JOBS]
    if unknown:
        raise HTTPException(422, f"Unknown sources: {unknown}")
    background.add_task(run_all.run, season, only, True)
    return {"started": True, "season": season, "sources": only or list(run_all.JOBS)}


@app.get("/api/schedule")
def get_schedule(season: int = config.DEFAULT_SEASON, week: int | None = None):
    return records(matchups.schedule(season, week))


@app.get("/api/fpa/yahoo")
def get_yahoo_fpa(season: int = config.DEFAULT_SEASON, pos: YahooPos = "QB",
                  mode: Literal["average", "total"] = "average"):
    df = fpa.yahoo_fpa(season, pos, mode)
    if not df.empty:
        df["fetched_at"] = df["fetched_at"].astype(str)
    return records(df)


@app.get("/api/fpa/weekly")
def get_weekly_fpa(season: int = config.DEFAULT_SEASON, pos: Pos = "QB",
                   through_week: int | None = None, recent_n: int = Query(4, ge=1, le=18)):
    return records(fpa.fpa_summary(season, pos, through_week, recent_n))


@app.get("/api/redzone/teams")
def get_redzone_teams(season: int = config.DEFAULT_SEASON,
                      side: Literal["offense", "defense"] = "offense",
                      through_week: int | None = None, last_n: int | None = Query(None, ge=1, le=18)):
    return records(redzone.team_redzone(season, side, through_week, last_n))


@app.get("/api/redzone/players")
def get_redzone_players(season: int = config.DEFAULT_SEASON, team: str | None = None,
                        through_week: int | None = None, last_n: int | None = Query(None, ge=1, le=18),
                        limit: int = Query(100, ge=1, le=1000)):
    return records(redzone.player_redzone(season, team, through_week, last_n).head(limit))


@app.get("/api/matchups")
def get_matchups(season: int = config.DEFAULT_SEASON, week: int | None = None, pos: Pos = "RB",
                 last_n: int | None = Query(None, ge=1, le=18), recent_n: int = Query(4, ge=1, le=18)):
    week = week or matchups.current_week(season)[0]
    return {"season": season, "week": week, "pos": pos,
            "score_components": matchups.SCORE_COMPONENTS,
            "rows": matchups.matchups(season, week, pos, last_n, recent_n)}


@app.get("/api/headtohead")
def get_head_to_head(season: int = config.DEFAULT_SEASON, week: int | None = None, game_id: str | None = None,
                     last_n: int | None = Query(None, ge=1, le=18), recent_n: int = Query(4, ge=1, le=18)):
    week = week or matchups.current_week(season)[0]
    return headtohead.head_to_head(season, week, game_id, last_n, recent_n)


@app.get("/api/matchups/grid")
def get_matchup_grid(season: int = config.DEFAULT_SEASON, week: int | None = None):
    """Every team this week with its 0-100 fantasy matchup score at QB, RB, WR and TE."""
    week = week or matchups.current_week(season)[0]
    return {"season": season, "week": week, "rows": matchups.grid(season, week)}


@app.get("/api/moneyline")
def get_moneyline(season: int = config.DEFAULT_SEASON, week: int | None = None):
    """Vegas moneyline odds for every game this week, with key team stats and NFL ranks (no predictions)."""
    week = week or matchups.current_week(season)[0]
    return {"season": season, "week": week, "games": moneyline.week_odds(season, week)}


@app.get("/api/props")
def get_props(season: int = config.DEFAULT_SEASON, week: int | None = None, game_id: str | None = None):
    """Matchup breakdown for one game: what each defense allows, QB and run tendencies, and player matchups."""
    week = week or matchups.current_week(season)[0]
    return props.game_props(season, week, game_id)


@app.get("/api/props/unders")
def get_best_unders(season: int = config.DEFAULT_SEASON, week: int | None = None):
    """Key players this week with a Tough matchup: the defense is one of the 10 stingiest for that specific stat."""
    week = week or matchups.current_week(season)[0]
    return props.best_props(season, week, "under")


@app.get("/api/props/overs")
def get_best_overs(season: int = config.DEFAULT_SEASON, week: int | None = None):
    """Key players this week with a Good matchup: the defense is one of the 10 that allow the most of that stat."""
    week = week or matchups.current_week(season)[0]
    return props.best_props(season, week, "over")
