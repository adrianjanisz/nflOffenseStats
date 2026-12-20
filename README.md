# NFL Matchup Analyzer

Weekly fantasy matchups and anytime TD projections for the current NFL week: a 0–100 fantasy matchup score for
every team's QBs, RBs, WRs and TEs, and a game-by-game breakdown of who is most likely to score a touchdown, built
from Vegas lines, red zone usage, fantasy production and live injury news.

- **Backend**: Python / FastAPI + DuckDB (`backend/`)
- **Frontend**: React + Vite (`frontend/`)

## What's in the app

| Tab | What it shows |
|---|---|
| **Head-to-Head** | Five views. **TD Scorers**: one game. Each offense against the other team's defense: red zone stats with league ranks (1–32), QB/RB/WR/TE matchup scores, Yahoo FPA, each team's top red zone players, and an **Anytime TD Outlook**: the 10 players most likely to score, plus the notable players who are out or on the injury report (model explained in `backend/app/analysis/tdscorers.py`). **Moneyline**: every game this week with the Vegas moneylines, the win chance they imply (bookmaker's margin removed), each team's starting QB and injury status, and key stats with NFL ranks: record, last 3, recent strength of schedule (the last 3 opponents' combined record, not counting games against that team; 1 = hardest), points for/against, offense and defense rank (opponent-adjusted EPA per play), pass/rush yards and turnover differential. No predictions: a backtest of 2025–26 showed a stats-based win model was clearly worse than the moneyline. **Player Props**: a matchup breakdown for one game. For each defense: what it allows per game with NFL ranks (pass attempts and yards, RB/WR/TE receptions and yards, red zone TD rate, sacks), target rates allowed, the opposing QB's tendencies (where he throws, how much he runs), the run game on both sides (including QB rush yards allowed), notes (rest, pass-rush spots), and each offense's key players (starting QB with passing and rushing yards, top 2 RBs, top 3 WRs, top TE) with every stat rated **Good** / **Average** / **Tough** by the defense's NFL rank in allowing it (top 10 / 11th–22nd / bottom 10), each with its reason. Coverage type, slot/outside alignment and run scheme aren't free in-season, so targets over the middle, deep targets and inside/outside runs stand in. No sportsbook lines are used, and the ratings haven't been backtested (`backend/app/analysis/props.py`). **Best Unders**: every key player this week with a **Tough** matchup for one of his stats, as in Player Props: the defense is one of the 10 stingiest in the NFL for that specific stat (#23–32; for receiving, against his position), however good it is overall. One card per player, ordered by how far below the NFL average the defense holds that stat. Only stats the player averages a real amount of are listed (QB rushing is left out: it didn't hold up in the backtest), and games already played are left out. **Best Overs**: the same for **Good** matchups (the 10 defenses that allow the most of that stat, #1–10), sorted by how far above the NFL average the defense is. Backtest (`python -m app.analysis.backtest_props --season 2025 --side under|over`, weeks 5+ of 2025 and 2026, with the player's own average standing in for the line since free historical lines don't exist): unders finished under 62.1% of the time vs 56.6% for every other key-player stat (66.3% for the 5 stingiest alone); overs finished over 44.0% vs 39.2%. Most stats finish under the player's own average (a few big games pull it up), so overs sit below 50% even when they beat the rest. |
| **Fantasy Matchups** | Every team playing this week in one grid, with a 0–100 fantasy matchup score for its QBs, RBs, WRs and TEs (hover a score for how it was built, click a row to open the game in Head-to-Head). |

Head-to-Head can use the full season or each team's last 3 or 5 games.

The app always shows the **current NFL week**, the only week with Vegas lines, which the TD Outlook and matchup
score rely on. A week stays open through its Monday night game, and the next week opens on Tuesday (Eastern time).
The API still accepts any `week` for testing and backtests.

## How the data works

```
nflverse (play-by-play, player stats, schedule, ─┐
          injury reports, weekly rosters)         │
Sleeper API (live injury status)             ─────┤
Yahoo points-against page (season to date)  ─────┤→ ingest jobs → backend/data/nfl.duckdb → API → React
                                                  │  (on startup if stale, or "Refresh data")
```

- Ingest jobs (`backend/app/ingest/run_all.py`) download each source, validate it, and replace that season's rows
  in DuckDB. Each source runs on its own, so if one fails the others still update and the app keeps showing the
  last good data. Every run is logged in the `ingest_runs` table.
- The API only reads from DuckDB, so it never scrapes or downloads during a request.
- `backend/data/` is git-ignored. Run the ingest command to rebuild it at any time.
- **Refresh on startup:** when the API starts and the data is more than 12 hours old (or missing), it refreshes
  everything in the background; the page shows "Refreshing…" and reloads when done. There is no schedule (the app
  isn't running 24/7). Otherwise use **Refresh data** (everything) or **Update injuries** (Sleeper only, use it right
  before kickoff). Turn the startup refresh off with `NFL_STARTUP_REFRESH=0`.

### Sources
- [nflverse](https://github.com/nflverse/nflverse-data): free, open NFL data that updates nightly during the
  season. It is the primary source for red zone stats, weekly fantasy points allowed (FPA), the official
  injury reports and weekly roster status (active, reserve/IR, inactive).
- [Sleeper API](https://docs.sleeper.com/): free, no key, non-commercial use. Live injury status that is updated
  through game day, including inactives announced about 90 minutes before kickoff. The TD Outlook drops a player
  if Sleeper *or* the official report/roster says he's out. Sleeper asks that its players endpoint be called at
  most once a day: the automatic startup refresh respects that, and the **Update injuries** button can fetch again (at most
  every 10 minutes) right before kickoff. Players are matched by NFL ID, then name, then last name + position.
- Yahoo `f1/pointsagainst`: season-to-date only, and it has no official API. It is shown as a cross-check
  (greyed out) and isn't used in any calculation. Fetched a few times a day at most.

### Definitions
- **Red zone**: a snap at the opponent's 20 or closer (`yardline_100 <= 20`).
- **RZ drive**: a drive with at least one red zone snap. **RZ TD%** = RZ drives that ended in a TD.
- **RZAtt**: red zone rush attempts (including QB scrambles). **RZTar**: red zone targets (sacks excluded).
  Kneels, spikes, 2-point tries and nullified plays are excluded.
- **FPA**: Yahoo half-PPR scoring (`backend/app/config.py` → `SCORING`). It matches Yahoo's numbers closely.
  Small gaps come from players that Yahoo and nflverse list at different positions.
- **Opponent-adjusted FPA**: each game a defense played is compared with what that offense usually scores at the
  position in its other games, so a defense isn't punished for facing good offenses.
- **Matchup score (0–100)**: weighted percentiles of the Vegas implied team total (35%), the offense's own fantasy
  points at the position (30%), the offense's red zone usage of the position (15%), the opponent's
  opponent-adjusted FPA (10%) and the red zone drives the opponent allows (10%). Team stats are ranked against all
  32 teams, implied totals against every implied total this season. Every input uses only games **before** the
  selected week. The weights come from a backtest of 2026 weeks 3–8, where Vegas and an offense's own production
  predicted weekly fantasy points best and "points allowed" stats were much weaker.
- **Anytime TD Outlook**: team TDs from the Vegas implied total (red zone stats when there's no line), split by each
  player's red zone carries/targets and share of yards, pulled 30% toward the position average. Out, Doubtful,
  reserve/IR and inactive players are removed and their work goes to teammates; Questionable players stay in,
  flagged. Traded/signed players count their games with previous teams (as per-game rates) until they
  have a history with the new team, shown with a "from IND"-style badge.

## Setup (Windows)

Requires Python 3.11+ and Node.js 22+.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.ingest.run_all --season 2026
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

Notes:
- Only one process can open `nfl.duckdb` at a time. While the API is running, update data with the
  **Refresh data** button instead of the ingest command (or stop the API first).
- The API doesn't pick up backend code changes unless it was started with `--reload`.

## Tests

```bash
cd backend
.venv\Scripts\python -m pytest
```

```bash
cd frontend
npm test
```

| Suite | What it covers |
|---|---|
| `backend/tests/test_analysis.py` | red zone counting rules, fantasy scoring, last-N windows with byes, matchups, head-to-head (on a small hand-built season) |
| `backend/tests/test_api.py` | every route responds (with data and for a season with no data), bad input is rejected with 422, refresh behaviour |
| `backend/tests/test_ingest.py` | a failing source is logged and keeps the last good data, re-runs don't duplicate rows, schema changes are detected |
| `backend/tests/test_yahoo.py` | Yahoo page parser against a saved copy of the page, plus half-PPR scoring matching Yahoo |
| `backend/tests/test_real_data.py` | runs the real ingest on the files in `backend/data/raw` and calls every endpoint across several weeks and every game of the next week (about 15 s; skipped if no data has been downloaded; deselect with `-m "not realdata"`) |
| `frontend/src/__tests__/` | sortable table, Head-to-Head rendering and logos, switching games and tabs, backend-down message |

GitHub Actions runs both suites on every push (`.github/workflows/tests.yml`).

## API
| Route | Purpose |
|---|---|
| `GET /api/status` | latest week, next week, last ingest per source |
| `POST /api/refresh?season=` | run the ingest jobs in the background |
| `GET /api/headtohead?season&week&game_id&last_n` | one game: both offenses vs the other defense, position scores, red zone players |
| `GET /api/props?season&week&game_id` | Player Props breakdown for one game |
| `GET /api/props/unders?season&week` | Best Unders: key players with a Tough matchup (10 stingiest defenses for that stat) this week |
| `GET /api/props/overs?season&week` | Best Overs: key players with a Good matchup (10 defenses allowing the most of that stat) this week |
| `GET /api/moneyline?season&week` | Vegas odds and team stats for every game of the week |
| `GET /api/matchups?season&week&pos&last_n` | weekly matchup table + score |
| `GET /api/fpa/weekly?season&pos&recent_n` | our FPA by defense, with week-by-week values |
| `GET /api/fpa/yahoo?season&pos&mode` | Yahoo points against (average/total) |
| `GET /api/redzone/teams?season&side&last_n` | team red zone stats (offense, or defense allowed) |
| `GET /api/redzone/players?season&team&last_n` | player RZAtt / RZTar / share of team opportunities |
| `GET /api/schedule?season&week` | schedule with Vegas lines |

Interactive API docs: http://localhost:8000/docs

## Credits

Play-by-play, player stats and schedules: [nflverse](https://github.com/nflverse/nflverse-data).
Season points-against: Yahoo Fantasy. Team logos are loaded from ESPN's CDN.
This is a personal analysis project and isn't affiliated with the NFL, Yahoo or ESPN.
