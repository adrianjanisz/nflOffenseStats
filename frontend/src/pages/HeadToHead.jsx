import { useEffect, useRef, useState } from "react";
import { Segmented, Select, Status, WeekLabel, WINDOW_OPTIONS } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";
import { logoUrl } from "../teams.js";
import { scoreTooltip } from "../score.js";
import { Rank, StatusBadge } from "../components/Badges.jsx";
import Moneyline from "./Moneyline.jsx";
import PlayerProps from "./PlayerProps.jsx";
import BestPicks from "./BestPicks.jsx";

const POS_USAGE = { QB: "RZ att+rushes", RB: "RZ carries+tgts", WR: "RZ targets", TE: "RZ targets" };

const num = (v, d = 2) => (v == null ? "–" : v.toFixed(d));
const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const signed = (v) => (v == null ? "–" : v > 0 ? `+${v}` : `${v}`);


function scoreStyle(score) {
  if (score == null) return undefined;
  const hue = Math.round((score / 100) * 130);
  return { background: `hsl(${hue} 70% var(--heat-l) / var(--heat-a))` };
}

function kickoff(g) {
  if (!g?.gameday) return "";
  const d = new Date(`${g.gameday}T12:00:00`);
  const day = d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  return `${day}${g.gametime ? ` · ${g.gametime} ET` : ""}`;
}

function GameHeader({ game, sides }) {
  const [away, home] = sides;
  const played = game.home_score != null;
  return (
    <div className="card game-header">
      {[away, home].map((s, i) => (
        <div key={s.team} className={`gh-team ${i ? "right" : ""}`}>
          <img
            className="gh-logo"
            src={logoUrl(s.team)}
            alt={`${s.team} logo`}
            onError={(e) => (e.currentTarget.style.visibility = "hidden")}
          />
          <div className="gh-info">
            <div className="gh-abbr">{s.team}</div>
            <div className="muted small">{i ? "Home" : "Away"}</div>
            {played ? (
              <div className="gh-score">{i ? game.home_score : game.away_score}</div>
            ) : (
              <div className="gh-implied">
                {num(s.implied_pts, 1)} <span className="muted small">implied pts</span>
              </div>
            )}
          </div>
        </div>
      ))}
      <div className="gh-mid">
        <div className="gh-at">{played ? "Final" : "@"}</div>
        <div className="small muted">{kickoff(game)}</div>
        <div className="small muted">
          {game.stadium}
          {game.roof ? ` · ${game.roof}` : ""}
        </div>
        {game.total_line != null && (
          <div className="small">
            {away.team} {signed(away.spread)} · O/U {game.total_line}
          </div>
        )}
      </div>
    </div>
  );
}

function SidePanel({ side }) {
  const { team, opp } = side;
  return (
    <div className="card side">
      <h2>
        {team} offense <span className="muted">vs</span> {opp} defense
      </h2>

      <h3>Red zone</h3>
      <table className="mini-table">
        <thead>
          <tr>
            <th className="left">Per game</th>
            <th>{team} offense</th>
            <th>{opp} allows</th>
          </tr>
        </thead>
        <tbody>
          {side.metrics.map((m) => (
            <tr key={m.key}>
              <td className="left">{m.label}</td>
              <td>
                {m.key === "rz_td_pct" ? pct(m.off) : num(m.off)} <Rank rank={m.off_rank} />
              </td>
              <td>
                {m.key === "rz_td_pct" ? pct(m.def) : num(m.def)} <Rank rank={m.def_rank} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Position matchups</h3>
      <table className="mini-table">
        <thead>
          <tr>
            <th className="left">Pos</th>
            <th title="Matchup score 0–100 (hover a score for its parts)">Score</th>
            <th>{team} usage/g</th>
            <th>{opp} allows/g</th>
            <th title="Yahoo season points against (rank, 1 = most allowed). Shown as a cross-check; not used in the score">
              Yahoo FPA
            </th>
          </tr>
        </thead>
        <tbody>
          {side.positions.map((p) => (
            <tr key={p.pos}>
              <td className="left">
                <b>{p.pos}</b> <span className="muted small">{POS_USAGE[p.pos]}</span>
              </td>
              <td>
                <span className="score-chip" style={scoreStyle(p.score)} title={scoreTooltip(p.score_parts)}>
                  {p.score == null ? "–" : p.score.toFixed(0)}
                </span>
              </td>
              <td>{num(p.team_usage)}</td>
              <td>{num(p.opp_allowed)}</td>
              <td className="muted">
                {num(p.opp_yahoo_pts_against, 1)}
                {p.opp_yahoo_rank != null && ` (${p.opp_yahoo_rank})`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>{team} red zone players</h3>
      {side.players.length ? (
        <table className="mini-table">
          <thead>
            <tr>
              <th className="left">Player</th>
              <th>RZAtt</th>
              <th>RZTar</th>
              <th>TDs</th>
              <th>Team share</th>
            </tr>
          </thead>
          <tbody>
            {side.players.map((p) => (
              <tr key={p.player_id}>
                <td className="left">
                  <b>{p.player_name}</b> <span className="muted small">{p.position}</span>
                </td>
                <td>{p.rz_att}</td>
                <td>{p.rz_tar}</td>
                <td>{(p.rz_rush_td || 0) + (p.rz_rec_td || 0)}</td>
                <td>{pct(p.rz_opp_share)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted small">No games played yet.</p>
      )}
    </div>
  );
}

function TdOutlook({ outlook }) {
  if (!outlook) return null;
  return (
    <div className="card td-outlook">
      <div className="td-head">
        <h2>Anytime TD Outlook</h2>
        <div className="td-teams">
          {outlook.teams.map((t) => (
            <span
              key={t.team}
              title={`${t.source === "vegas" ? "Total from the Vegas implied points" : "No Vegas line: total from red zone stats"}. ${t.exp_rz_tds} from red zone drives + ${t.exp_long_tds} from longer plays`}
            >
              <img src={logoUrl(t.team)} alt="" className="td-logo" />
              <b>{t.team}</b> {t.exp_tds.toFixed(1)} projected TDs
            </span>
          ))}
        </div>
      </div>
      <p className="muted small">
        Top 10 players most likely to score a rushing or receiving TD in this game. Each team's projected TDs come from
        the Vegas implied points, then get split by each player's red zone carries and targets (adjusted for what this
        defense allows to their position) and share of yards, and are pulled partway toward the position average.
        Players who are out, doubtful, on reserve/IR or inactive are left out and their work goes to teammates.
        {" "}
        {outlook.injuries_updated
          ? `Live injury statuses from Sleeper, updated ${outlook.injuries_updated.slice(5)} (use “Update injuries” before kickoff for game-day inactives).`
          : "No live injury statuses yet: click “Update injuries”."}
      </p>
      <div className="table-scroll">
        <table className="mini-table">
          <thead>
            <tr>
              <th className="left">#</th>
              <th className="left">Player</th>
              <th className="left" title="Chance to score at least one TD">TD chance</th>
              <th title="Projected touchdowns">Proj TDs</th>
              <th title="Red zone carries per game">RZ carries/g</th>
              <th title="Red zone targets per game">RZ tgts/g</th>
              <th title="Share of the team's red zone scoring chances, after the matchup adjustment">RZ share</th>
              <th title="Share of the team's rushing + receiving yards">Yards share</th>
              <th title="How much this defense funnels red zone work to the position (1.00 = league average)">Matchup</th>
              <th title="Rushing + receiving TDs in the selected window">TDs</th>
            </tr>
          </thead>
          <tbody>
            {outlook.players.map((p, i) => (
              <tr key={p.player_id}>
                <td className="left muted">{i + 1}</td>
                <td className="left">
                  <img src={logoUrl(p.team)} alt="" className="td-logo" />
                  <b>{p.player_name}</b> <span className="muted small">{p.position}</span>
                  <StatusBadge status={p.status} injury={p.injury} source={p.status_source} />
                  {p.joined_from && (
                    <span
                      className="moved-badge"
                      title={`Joined from ${p.joined_from} (trade or signing). His games there count too, until he has a history with ${p.team}.`}
                    >
                      from {p.joined_from}
                    </span>
                  )}
                </td>
                <td className="left">
                  <div className="td-bar" title={`${(p.td_prob * 100).toFixed(1)}%`}>
                    <div className="td-bar-fill" style={{ width: `${Math.round(p.td_prob * 100)}%` }} />
                    <span>{Math.round(p.td_prob * 100)}%</span>
                  </div>
                </td>
                <td>{p.exp_tds.toFixed(2)}</td>
                <td>{p.rz_att_pg.toFixed(1)}</td>
                <td>{p.rz_tar_pg.toFixed(1)}</td>
                <td>{pct(p.rz_share)}</td>
                <td>{pct(p.yard_share)}</td>
                <td>{p.matchup_factor.toFixed(2)}×</td>
                <td>{p.tds}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <InjuryList injuries={outlook.injuries || []} />
    </div>
  );
}

function InjuryList({ injuries }) {
  return (
    <>
      <h3 className="injury-head">Notable injuries</h3>
      {injuries.length ? (
        <div className="table-scroll">
          <table className="mini-table">
            <thead>
              <tr>
                <th className="left">Player</th>
                <th className="left">Status</th>
                <th className="left" title="Where the status comes from: Sleeper (live, incl. game-day), the official injury report, or the weekly roster">Source</th>
                <th className="left">Injury</th>
                <th className="left" title="Latest practice participation this week">Practice</th>
                <th title="Share of the team's red zone scoring chances when healthy">Usual RZ share</th>
                <th title="Share of the team's rushing + receiving yards when healthy">Usual yards share</th>
                <th title="Games played out of the team's games in the window">Games</th>
                <th title="Rushing + receiving TDs in the selected window">TDs</th>
              </tr>
            </thead>
            <tbody>
              {injuries.map((p) => (
                <tr key={p.player_id} className={p.excluded ? "" : "muted-row"}>
                  <td className="left">
                    <img src={logoUrl(p.team)} alt="" className="td-logo" />
                    <b>{p.player_name}</b> <span className="muted small">{p.position}</span>
                  </td>
                  <td className="left">
                    <StatusBadge status={p.status} injury={p.injury} source={p.status_source} />{" "}
                    <span className="small">{p.excluded ? `${p.status} · not in ranking` : `${p.status} · still ranked`}</span>
                  </td>
                  <td className="left small">{p.status_source || "–"}</td>
                  <td className="left">{p.injury || "–"}</td>
                  <td className="left">{p.practice || "–"}</td>
                  <td>{pct(p.usual_rz_share)}</td>
                  <td>{pct(p.usual_yard_share)}</td>
                  <td>
                    {p.games_played}/{p.games}
                  </td>
                  <td>{p.tds}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted small">No notable players from either team are on the injury report or reserve list.</p>
      )}
    </>
  );
}

/** Head-to-Head: TD Scorers (one game), Moneyline (whole week), Player Props (one game), Best Unders or Best Overs (whole week). */
export default function HeadToHead({ season, status, reloadKey, openGame }) {
  const week = status?.current_week; // fixed: the current NFL week (next week opens Tuesday)
  const [view, setView] = useState("td");
  // Kept here so they survive switching views
  const [gameId, setGameId] = useState(openGame || ""); // a game clicked on the Fantasy Matchups grid
  const [win, setWin] = useState("");

  const shownWeek = useRef(week);
  useEffect(() => {
    if (week !== shownWeek.current) {
      shownWeek.current = week;
      setGameId(""); // a new week starts on its default game
    }
  }, [week]);

  return (
    <section>
      <div className="view-switch">
        <Segmented
          options={[
            { value: "td", label: "TD Scorers" },
            { value: "moneyline", label: "Moneyline" },
            { value: "props", label: "Player Props" },
            { value: "unders", label: "Best Unders" },
            { value: "overs", label: "Best Overs" },
          ]}
          value={view}
          onChange={setView}
        />
      </div>
      {view === "td" ? (
        <TdScorers {...{ season, status, week, reloadKey, gameId, setGameId, win, setWin }} />
      ) : view === "props" ? (
        <PlayerProps {...{ season, status, week, reloadKey, gameId, setGameId }} />
      ) : view === "unders" || view === "overs" ? (
        <BestPicks key={view} side={view === "unders" ? "under" : "over"} {...{ season, status, week, reloadKey }} />
      ) : (
        <>
          <div className="controls">
            <WeekLabel status={status} />
          </div>
          <Moneyline season={season} week={week} reloadKey={reloadKey} />
        </>
      )}
    </section>
  );
}

function TdScorers({ season, status, week, reloadKey, gameId, setGameId, win, setWin }) {
  const { data, loading, error } = useApi(
    "headtohead",
    { season, week: week || undefined, game_id: gameId, last_n: win },
    reloadKey
  );

  const gameOptions = (data?.games || []).map((g) => ({
    value: g.game_id,
    label: `${g.away_team} @ ${g.home_team}${g.home_score != null ? ` (${g.away_score}-${g.home_score})` : ""}`,
  }));

  return (
    <>
      <div className="controls">
        <WeekLabel status={status} />
        <Select label="Game" options={gameOptions} value={data?.game?.game_id ?? gameId} onChange={setGameId} />
        <Segmented label="Red zone window" options={WINDOW_OPTIONS} value={win} onChange={setWin} />
      </div>
      <p className="hint">
        Stats use games <b>before</b> week {data?.week ?? week}. Rank chips: 1 = most in the league (green), 32 = least.
        For a defense, rank 1 means it allows the most, which is good for the offense.
      </p>
      <Status loading={loading && !data} error={error} />
      {data?.game && data.sides.length === 2 && (
        <>
          <GameHeader game={data.game} sides={data.sides} />
          <div className="h2h-grid">
            {data.sides.map((s) => (
              <SidePanel key={s.team} side={s} />
            ))}
          </div>
          <TdOutlook outlook={data.td_outlook} />
        </>
      )}
      {data && !data.game && <div className="notice">No games scheduled for this week.</div>}
    </>
  );
}
