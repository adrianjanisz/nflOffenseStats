import { Status } from "../components/Controls.jsx";
import { Rank, StatusBadge } from "../components/Badges.jsx";
import { useApi } from "../useApi.js";
import { logoUrl } from "../teams.js";

const ml = (v) => (v == null ? "–" : v > 0 ? `+${v}` : `${v}`);
const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const num = (v, d = 1) => (v == null ? "–" : v.toFixed(d));
const signed = (v) => (v == null ? "–" : v > 0 ? `+${v}` : `${v}`);
const epa = (v) => (v == null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(2)}`);

// Rows of the side-by-side stat table: label, value formatter, rank key, tooltip
const ROWS = [
  { label: "Record", value: (s) => s.record ?? "–", rank: "win_pct_rank" },
  { label: "Last 3", value: (s) => s.last3 || "–" },
  {
    label: "Recent schedule",
    value: (s) => s.sos_record ?? "–",
    rank: "sos_pct_rank",
    title: "Combined record this season of the last 3 opponents (not counting their games against this team). Rank 1 = hardest recent schedule in the NFL. Hover a team's number to see the opponents.",
    cellTitle: (s) => (s.sos_games || []).map((g) => `${g.home ? "vs" : "@"} ${g.opp} (${g.record})`).join(", "),
  },
  { label: "Points / game", value: (s) => num(s.ppg), rank: "ppg_rank" },
  { label: "Points allowed / game", value: (s) => num(s.pa_pg), rank: "pa_pg_rank" },
  {
    label: "Offense rank",
    value: (s) => epa(s.off_epa),
    rank: "off_epa_rank",
    title: "EPA per play (expected points added), adjusted for the defenses faced. Higher is better; the best single measure of an offense.",
  },
  {
    label: "Defense rank",
    value: (s) => epa(s.def_epa),
    rank: "def_epa_rank",
    title: "EPA per play allowed, adjusted for the offenses faced. Lower is better.",
  },
  { label: "Pass yards / game", value: (s) => num(s.pass_ypg), rank: "pass_ypg_rank" },
  { label: "Rush yards / game", value: (s) => num(s.rush_ypg), rank: "rush_ypg_rank" },
  { label: "Turnover differential", value: (s) => signed(s.to_diff), rank: "to_diff_rank", title: "Takeaways minus giveaways this season" },
];

function kickoff(g) {
  if (!g.gameday) return "";
  const d = new Date(`${g.gameday}T12:00:00`);
  return `${d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}${g.gametime ? ` · ${g.gametime} ET` : ""}`;
}

function Side({ t, align }) {
  return (
    <div className={`ml-side ${align}`}>
      <img src={logoUrl(t.team)} alt={`${t.team} logo`} className="ml-logo" />
      <div>
        <div className="ml-team">{t.team}</div>
        <div className="ml-odds" title={t.moneyline != null ? `Decimal odds: total return per 1 staked (American ${ml(t.moneyline)})` : ""}>
          {t.decimal_odds != null ? t.decimal_odds.toFixed(2) : "–"}
        </div>
        {t.score != null && <div className="ml-score">{t.score}</div>}
      </div>
    </div>
  );
}

function GameCard({ g }) {
  const { away, home } = g;
  const hasLine = away.win_prob != null;
  const fav = !hasLine ? null : away.win_prob > home.win_prob ? away : home;
  return (
    <div className="card ml-card">
      <div className="ml-head">
        <Side t={away} align="left" />
        <div className="ml-mid">
          <div className="muted small">{kickoff(g)}</div>
          {g.total_line != null && (
            <div className="small">
              {fav ? `${fav.team} ${g.spread_line > 0 ? `-${Math.abs(g.spread_line)}` : g.spread_line === 0 ? "PK" : `-${Math.abs(g.spread_line)}`}` : ""} · O/U{" "}
              {g.total_line}
            </div>
          )}
          {away.score != null && <div className="small muted">Final</div>}
        </div>
        <Side t={home} align="right" />
      </div>

      {hasLine ? (
        <div className="ml-prob" title="Win chance implied by the moneylines, with the bookmaker's margin removed">
          <div className="ml-prob-bar">
            <div className="ml-prob-away" style={{ width: `${away.win_prob * 100}%` }} />
          </div>
          <div className="ml-prob-labels small">
            <span>
              {away.team} <b>{pct(away.win_prob)}</b>
            </span>
            <span className="muted">Vegas win chance</span>
            <span>
              <b>{pct(home.win_prob)}</b> {home.team}
            </span>
          </div>
        </div>
      ) : (
        <p className="muted small ml-noline">No Vegas line yet for this game.</p>
      )}

      <table className="mini-table ml-table">
        <tbody>
          <tr>
            <td className="left">
              <QB qb={away.qb} />
            </td>
            <td className="ml-label">Starting QB</td>
            <td>
              <QB qb={home.qb} />
            </td>
          </tr>
          {away.implied_pts != null && (
            <tr>
              <td className="left">{num(away.implied_pts)}</td>
              <td className="ml-label" title="Points Vegas expects each team to score (from the spread and total)">
                Implied points
              </td>
              <td>{num(home.implied_pts)}</td>
            </tr>
          )}
          {ROWS.map((r) => (
            <tr key={r.label}>
              <td className="left" title={r.cellTitle?.(away.stats)}>
                {r.value(away.stats)} {r.rank && <Rank rank={away.stats[r.rank]} />}
              </td>
              <td className="ml-label" title={r.title}>
                {r.label}
              </td>
              <td title={r.cellTitle?.(home.stats)}>
                {r.rank && <Rank rank={home.stats[r.rank]} />} {r.value(home.stats)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function QB({ qb }) {
  if (!qb) return <span className="muted">–</span>;
  return (
    <>
      {qb.name} <StatusBadge status={qb.status} injury={qb.injury} source={qb.source} />
    </>
  );
}

/** Every game this week: Vegas moneyline odds and key team stats side by side. No predictions. */
export default function Moneyline({ season, week, reloadKey }) {
  const { data, loading, error } = useApi("moneyline", { season, week }, reloadKey);
  return (
    <>
      <p className="hint">
        What Vegas says for every game this week: moneyline odds (decimal: total return per 1 staked) and the win chance
        they imply (bookmaker's margin removed), with each team's key stats. Rank chips: 1 = best in the NFL (green), 32 = worst; for recent schedule, 1 = hardest.
        Stats use games before this week.
      </p>
      <Status loading={loading && !data} error={error} />
      {data && (
        <div className="ml-grid">
          {data.games.map((g) => (
            <GameCard key={g.game_id} g={g} />
          ))}
        </div>
      )}
    </>
  );
}
