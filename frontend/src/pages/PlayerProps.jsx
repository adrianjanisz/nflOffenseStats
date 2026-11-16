import { Select, Status, WeekLabel } from "../components/Controls.jsx";
import { StatusBadge } from "../components/Badges.jsx";
import { useApi } from "../useApi.js";
import { logoUrl } from "../teams.js";

function Lines({ title, lines }) {
  if (!lines?.length) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul className="pp-lines">
        {lines.map((l) => (
          <li key={l.text} className={`pp-${l.tone}`}>
            {l.text}
          </li>
        ))}
      </ul>
    </>
  );
}

const LEAN_LABEL = { good: "Good", average: "Average", tough: "Tough" };

function Matchups({ matchups, offense }) {
  return (
    <>
      <h3>{offense} player matchups</h3>
      {matchups.length ? (
        <div className="table-scroll">
          <table className="mini-table pp-matchups">
            <thead>
              <tr>
                <th className="left">Player</th>
                <th className="left">Stat</th>
                <th title="His average per game this season">Avg / game</th>
                <th className="left">Matchup</th>
                <th className="left">Why</th>
              </tr>
            </thead>
            <tbody>
              {matchups.map((m, i) => (
                <tr key={`${m.player_id}-${m.stat}`} className={i > 0 && matchups[i - 1].player_id !== m.player_id ? "pp-new-player" : ""}>
                  <td className="left">
                    <b>{m.player_name}</b> <span className="muted small">{m.position}</span>
                    <StatusBadge status={m.status} injury={m.injury} />
                  </td>
                  <td className="left">{m.stat}</td>
                  <td>{m.avg.toFixed(1)}</td>
                  <td className="left">
                    <span
                      className={`pp-lean ${m.lean}`}
                      title={`Defense ranks ${m.def_rank} of 32 in ${m.stat.toLowerCase()} allowed (1 = allows the most). Good = top 10, Tough = bottom 10.`}
                    >
                      {LEAN_LABEL[m.lean]}
                    </span>
                  </td>
                  <td className="left pp-why">{m.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted small">No games played yet for this offense's players.</p>
      )}
    </>
  );
}

function Side({ s }) {
  return (
    <div className="card side pp-side">
      <h2>
        <img src={logoUrl(s.defense)} alt="" className="td-logo" />
        {s.defense} defense <span className="muted">vs</span> {s.offense} offense
      </h2>
      <Lines title="Data outliers" lines={s.outliers} />
      <Lines title="Targets allowed" lines={s.targets} />
      {s.qb && (
        <>
          <h3>
            {s.qb.name} <StatusBadge status={s.qb.status} injury={s.qb.injury} source={s.qb.source} />
          </h3>
          {s.qb.lines.length ? (
            <ul className="pp-lines">
              {s.qb.lines.map((l) => (
                <li key={l.text}>{l.text}</li>
              ))}
            </ul>
          ) : (
            <p className="muted small">Not enough throws this season to show his tendencies.</p>
          )}
        </>
      )}
      <Lines title={`Run game: ${s.defense} defense`} lines={s.run} />
      <Lines title={`Run game: ${s.offense} offense`} lines={s.offense_run.map((l) => ({ ...l, tone: "neutral" }))} />
      {s.notes.length > 0 && (
        <>
          <h3>Notes</h3>
          <ul className="pp-lines">
            {s.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
      <Matchups matchups={s.matchups} offense={s.offense} />
    </div>
  );
}

/** One game: what each defense allows, QB and run tendencies, and the players those point to. */
export default function PlayerProps({ season, status, week, reloadKey, gameId, setGameId }) {
  const { data, loading, error } = useApi("props", { season, week: week || undefined, game_id: gameId }, reloadKey);
  const gameOptions = (data?.games || []).map((g) => ({
    value: g.game_id,
    label: `${g.away_team} @ ${g.home_team}${g.home_score != null ? ` (${g.away_score}-${g.home_score})` : ""}`,
  }));
  return (
    <>
      <div className="controls">
        <WeekLabel status={status} />
        <Select label="Game" options={gameOptions} value={data?.game?.game_id ?? gameId} onChange={setGameId} />
      </div>
      <p className="hint">
        What each defense allows per game with its NFL rank, where the opposing QB and run game like to go, and
        each offense's key players (starting QB, top 2 RBs, top 3 WRs, top TE) rated <b>Good</b> / <b>Average</b> /{" "}
        <b>Tough</b> by how much the defense allows of that stat (top 10 / middle / bottom 10 in the NFL).{" "}
        <span className="pp-good">Green</span> = good for the offense's players, <span className="pp-tough">red</span> = tough. Stats use games before week {data?.week ?? week}. Coverage, slot /
        outside alignment and run scheme aren't available for free, so targets over the middle, deep targets and inside
        / outside runs stand in for them. No sportsbook lines are used.
      </p>
      <Status loading={loading && !data} error={error} />
      {data?.game && data.sides.length > 0 && (
        <div className="h2h-grid">
          {data.sides.map((s) => (
            <Side key={s.defense} s={s} />
          ))}
        </div>
      )}
      {data?.game && data.sides.length === 0 && <div className="notice">No games played yet this season.</div>}
      {data && !data.game && <div className="notice">No games scheduled for this week.</div>}
    </>
  );
}
