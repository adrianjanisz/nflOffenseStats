import { useEffect, useState } from "react";
import { Segmented, Select, Status, WEEKS, WINDOW_OPTIONS } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";
import { logoUrl } from "../teams.js";

const PART_LABELS = {
  opp_fpa_pg: "Opp FPA (season)",
  opp_fpa_recent_pg: "Opp FPA (last 4)",
  opp_pos_rz_opps_allowed_pg: "Opp RZ usage allowed",
  opp_rz_drives_allowed_pg: "Opp RZ drives allowed",
  team_pos_rz_opps_pg: "Team RZ usage",
  team_rz_drives_pg: "Team RZ drives",
  implied_pts: "Implied points",
};

const POS_USAGE = { QB: "RZ att+rushes", RB: "RZ carries+tgts", WR: "RZ targets", TE: "RZ targets" };

const num = (v, d = 2) => (v == null ? "–" : v.toFixed(d));
const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const signed = (v) => (v == null ? "–" : v > 0 ? `+${v}` : `${v}`);

/** Rank chip: 1 (green) = most in the league, 32 (red) = least. */
function Rank({ rank }) {
  if (rank == null) return null;
  const hue = Math.round((1 - (rank - 1) / 31) * 130);
  return (
    <span className="rank" style={{ background: `hsl(${hue} 70% var(--heat-l) / var(--heat-a))` }}>
      {rank}
    </span>
  );
}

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
            <th title="Yahoo season points against (rank, 1 = most allowed)">Yahoo FPA</th>
          </tr>
        </thead>
        <tbody>
          {side.positions.map((p) => (
            <tr key={p.pos}>
              <td className="left">
                <b>{p.pos}</b> <span className="muted small">{POS_USAGE[p.pos]}</span>
              </td>
              <td>
                <span
                  className="score-chip"
                  style={scoreStyle(p.score)}
                  title={
                    p.score_parts
                      ? Object.entries(p.score_parts)
                          .map(([k, v]) => `${PART_LABELS[k] || k}: ${v ?? "–"}`)
                          .join("\n")
                      : ""
                  }
                >
                  {p.score == null ? "–" : p.score.toFixed(0)}
                </span>
              </td>
              <td>{num(p.team_usage)}</td>
              <td>{num(p.opp_allowed)}</td>
              <td>
                {num(p.opp_yahoo_pts_against, 1)} <Rank rank={p.opp_yahoo_rank} />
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

export default function HeadToHead({ season, status, reloadKey }) {
  const [week, setWeek] = useState(null);
  const [gameId, setGameId] = useState("");
  const [win, setWin] = useState("");

  useEffect(() => {
    if (status?.next_week && week == null) setWeek(String(status.next_week));
  }, [status, week]);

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
    <section>
      <div className="controls">
        <Select
          label="Week"
          options={WEEKS}
          value={week ?? ""}
          onChange={(w) => {
            setWeek(w);
            setGameId("");
          }}
        />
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
        </>
      )}
      {data && !data.game && <div className="notice">No games scheduled for this week.</div>}
    </section>
  );
}
