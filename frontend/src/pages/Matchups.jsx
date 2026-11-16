import DataTable from "../components/DataTable.jsx";
import { Status, WeekLabel } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";
import { scoreTooltip } from "../score.js";
import { logoUrl } from "../teams.js";

const POSITIONS = ["QB", "RB", "WR", "TE"];

/** Every team this week, with a 0-100 fantasy matchup score at each position. Click a row for Head-to-Head. */
export default function Matchups({ season, status, reloadKey, onOpenGame }) {
  const week = status?.current_week;
  const { data, loading, error } = useApi("matchups/grid", { season, week }, reloadKey);
  const rows = data?.rows || [];
  const played = rows.some((r) => r.team_score != null);

  const columns = [
    {
      key: "team",
      label: "Team",
      align: "left",
      fmt: (v) => (
        <>
          <img src={logoUrl(v)} alt="" className="td-logo" />
          <b>{v}</b>
        </>
      ),
    },
    { key: "opp", label: "Opp", align: "left", fmt: (v, r) => `${r.home ? "vs" : "@"} ${v}` },
    ...(played
      ? [{ key: "team_score", label: "Final", fmt: (v, r) => (v == null ? "–" : `${v}-${r.opp_score}`) }]
      : []),
    {
      key: "implied_pts",
      label: "Implied pts",
      title: "Vegas implied team points",
      fmt: (v) => (v == null ? "–" : v.toFixed(1)),
    },
    ...POSITIONS.map((pos) => ({
      key: pos,
      label: pos,
      title: `Fantasy matchup score for ${pos}s, 0–100 (hover a score to see how it was built)`,
      heat: "high",
      fmt: (v, r) => (
        <span className="score" title={scoreTooltip(r[`${pos}_parts`])}>
          {v == null ? "–" : v.toFixed(0)}
        </span>
      ),
    })),
  ];

  return (
    <section>
      <div className="controls">
        <WeekLabel status={status} />
      </div>
      <p className="hint">
        Fantasy matchup score (0–100) for each team's QBs, RBs, WRs and TEs this week. Higher = better matchup. Built from
        Vegas implied points, the team's own fantasy production at the position, its red zone usage, and what the opponent
        allows. Click a header to sort, hover a score for details, click a row to open the game.
      </p>
      <Status loading={loading && !data} error={error} />
      {data && (
        <DataTable columns={columns} rows={rows} onRowClick={onOpenGame ? (r) => onOpenGame(r.game_id) : undefined} />
      )}
    </section>
  );
}
