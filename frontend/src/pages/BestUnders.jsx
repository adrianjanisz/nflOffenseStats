import { useState } from "react";
import { Segmented, Status, WeekLabel } from "../components/Controls.jsx";
import { StatusBadge } from "../components/Badges.jsx";
import { useApi } from "../useApi.js";
import { logoUrl } from "../teams.js";

const POSITIONS = ["All", "QB", "RB", "WR", "TE"];

function kickoff(p) {
  if (!p.gameday) return "";
  const d = new Date(`${p.gameday}T12:00:00`);
  return `${d.toLocaleDateString(undefined, { weekday: "short" })}${p.gametime ? ` ${p.gametime} ET` : ""}`;
}

/** One player per card, in the order of their toughest stat (rows come sorted from the API). */
function groupByPlayer(rows) {
  const cards = new Map();
  for (const r of rows) {
    if (!cards.has(r.player_id)) cards.set(r.player_id, { ...r, stats: [] });
    cards.get(r.player_id).stats.push(r);
  }
  return [...cards.values()];
}

function StatRow({ s }) {
  // Bar: what the defense allows, as a share of the NFL average (the tick at 100%)
  const share = s.league_avg ? Math.min(s.def_allows / s.league_avg, 1.25) : null;
  const vs = s.vs_avg == null ? null : Math.round(s.vs_avg * 100);
  return (
    <div className="bu-stat">
      <div className="bu-stat-head">
        <span className="bu-stat-name">{s.stat}</span>
        <span className="bu-avg" title="His average per game this season">
          {s.avg.toFixed(1)} <span className="muted small">/ game</span>
        </span>
      </div>
      <div className="bu-meter-row">
        <div
          className="bu-meter"
          title={`${s.opp} allows ${s.def_allows} a game; NFL average ${s.league_avg} (the tick)`}
        >
          <div className="bu-meter-fill" style={{ width: `${(share / 1.25) * 100}%` }} />
          <div className="bu-meter-avg" style={{ left: `${(1 / 1.25) * 100}%` }} />
        </div>
        <span className="bu-vs">{vs != null ? `${vs}%` : "–"}</span>
        <span className="bu-rank" title={`${s.opp} ranks ${s.def_rank} of 32 in ${s.stat.toLowerCase()} allowed (32 = allows the least)`}>
          #{s.def_rank}
        </span>
      </div>
      <div className="bu-allow small muted">
        {s.opp} allows {s.def_allows.toFixed(1)} a game · NFL avg {s.league_avg.toFixed(1)}
      </div>
      <p className="bu-why">{s.reason}</p>
    </div>
  );
}

function PlayerCard({ p }) {
  return (
    <div className="card bu-card">
      <div className="bu-head">
        <img src={logoUrl(p.team)} alt={`${p.team} logo`} className="bu-logo" />
        <div className="bu-who">
          <div className="bu-name">
            {p.player_name} <span className="muted small">{p.position}</span>{" "}
            <StatusBadge status={p.status} injury={p.injury} />
          </div>
          <div className="small muted">
            {p.team} {p.home ? "vs" : "@"} {p.opp} · {kickoff(p)}
          </div>
        </div>
        <img src={logoUrl(p.opp)} alt={`${p.opp} logo`} className="bu-logo bu-opp" title={`${p.opp} defense`} />
      </div>
      {p.stats.map((s) => (
        <StatRow key={s.stat} s={s} />
      ))}
    </div>
  );
}

/** Every key player this week with a Tough matchup: the defense is one of the 10 stingiest for that specific stat. */
export default function BestUnders({ season, status, week, reloadKey }) {
  const { data, loading, error } = useApi("props/unders", { season, week: week || undefined }, reloadKey);
  const [pos, setPos] = useState("All");
  const rows = (data?.players || []).filter((r) => pos === "All" || r.position === pos);
  const cards = groupByPlayer(rows);
  return (
    <>
      <div className="controls">
        <WeekLabel status={status} />
        <Segmented label="Position" options={POSITIONS} value={pos} onChange={setPos} />
      </div>
      <p className="hint">
        Key players (starting QB, top 2 RBs, top 3 WRs, top TE) with a <b>Tough</b> matchup this week, the same as in
        Player Props: the defense ranks in the <b>10 stingiest in the NFL for that specific stat</b> (#23–32), for receiving
        against his position. It's about the stat, not the defense overall: SF can be Tough for an RB's rushing yards and
        not for a WR's receiving yards. Only stats he averages a real amount of are listed; QB rushing is left out (it didn't hold up in the backtest). The bar shows what the defense allows per game against the NFL average (the tick); the
        percentage is how far below average that is. Players are ordered by their toughest matchup (the biggest
        percentage). In a backtest of 2025 and 2026 (weeks 5+), these
        picks finished under the player's own average 62% of the time (66% for the 5 stingiest), against 57% for
        everyone else. Stats use games before
        week {data?.week ?? week}; games already played are left out. No sportsbook lines are used, so compare with the
        line yourself.
      </p>
      <Status loading={loading && !data} error={error} />
      {data && data.games === 0 && <div className="notice">No games left to play this week.</div>}
      {data && data.games > 0 && cards.length === 0 && (
        <div className="notice">No tough matchups{pos !== "All" ? ` for ${pos}s` : ""} this week.</div>
      )}
      {cards.length > 0 && (
        <>
          <p className="small muted bu-count">
            {cards.length} player{cards.length === 1 ? "" : "s"} · {rows.length} stat{rows.length === 1 ? "" : "s"}
          </p>
          <div className="bu-grid">
            {cards.map((p) => (
              <PlayerCard key={p.player_id} p={p} />
            ))}
          </div>
        </>
      )}
    </>
  );
}
