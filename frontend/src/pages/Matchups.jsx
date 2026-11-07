import { useEffect, useState } from "react";
import DataTable, { fmt } from "../components/DataTable.jsx";
import { Segmented, Select, Status, WEEKS, WINDOW_OPTIONS } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";

const POS_OPPS_LABEL = {
  QB: "RZ pass att + QB rushes",
  RB: "RB RZ rushes + targets",
  WR: "WR RZ targets",
  TE: "TE RZ targets",
};

// Short header wording for what the position's red zone usage counts.
const POS_USAGE = {
  QB: "RZ att+rushes",
  RB: "RZ carries+tgts",
  WR: "RZ targets",
  TE: "RZ targets",
};

const PART_LABELS = {
  opp_fpa_pg: "Opp FPA (season)",
  opp_fpa_recent_pg: "Opp FPA (last 4)",
  opp_pos_rz_opps_allowed_pg: "Opp RZ usage allowed",
  opp_rz_drives_allowed_pg: "Opp RZ drives allowed",
  team_pos_rz_opps_pg: "Team RZ usage",
  team_rz_drives_pg: "Team RZ drives",
  implied_pts: "Implied points",
};

const withRank = (v, rank) => (v == null ? "–" : `${v.toFixed(1)}${rank ? ` (${rank})` : ""}`);

export default function Matchups({ season, status, reloadKey }) {
  const [week, setWeek] = useState(null);
  const [pos, setPos] = useState("RB");
  const [win, setWin] = useState("");

  useEffect(() => {
    if (status?.next_week && week == null) setWeek(String(status.next_week));
  }, [status, week]);

  const { data, loading, error } = useApi(
    "matchups",
    { season, week: week || undefined, pos, last_n: win },
    reloadKey
  );
  const rows = data?.rows || [];
  const played = rows.some((r) => r.team_score != null);

  const columns = [
    { key: "team", label: "Team", align: "left", fmt: (v) => <b>{v}</b> },
    { key: "opp", label: "Opp", align: "left", fmt: (v, r) => `${r.home ? "vs" : "@"} ${v}` },
    ...(played
      ? [{ key: "team_score", label: "Final", fmt: (v, r) => (v == null ? "–" : `${v}-${r.opp_score}`) }]
      : []),
    {
      key: "score",
      label: "Score",
      title: "Matchup score 0–100: average league percentile of the components (hover a cell)",
      heat: "high",
      fmt: (v, r) => (
        <span
          className="score"
          title={
            r.score_parts
              ? Object.entries(r.score_parts)
                  .map(([k, p]) => `${PART_LABELS[k] || k}: ${p ?? "–"}`)
                  .join("\n")
              : ""
          }
        >
          {v == null ? "–" : v.toFixed(0)}
        </span>
      ),
    },
    { key: "implied_pts", label: "Implied", title: "Vegas implied team points", heat: "high", fmt: fmt.n1 },
    { key: "spread", label: "Spread", fmt: fmt.signed },
    { key: "team_rz_drives_pg", label: "Off RZ drives/g", title: "Offense red zone drives per game", heat: "high", fmt: fmt.n2 },
    { key: "team_pos_rz_opps_pg", label: `Off ${pos} ${POS_USAGE[pos]}/g`, title: POS_OPPS_LABEL[pos] + " per game", heat: "high", fmt: fmt.n2 },
    { key: "opp_rz_drives_allowed_pg", label: "Opp RZ drives allowed/g", heat: "high", fmt: fmt.n2 },
    { key: "opp_pos_rz_opps_allowed_pg", label: `Opp ${pos} ${POS_USAGE[pos]} allowed/g`, title: POS_OPPS_LABEL[pos] + " allowed per game", heat: "high", fmt: fmt.n2 },
    { key: "opp_rz_td_pct_allowed", label: "Opp RZ TD% allowed", heat: "high", fmt: fmt.pct },
    { key: "opp_yahoo_pts_against", label: "Yahoo FPA", title: "Yahoo season points against (rank, 1 = most allowed)", heat: "high", fmt: (v, r) => withRank(v, r.opp_yahoo_rank) },
  ];

  return (
    <section>
      <div className="controls">
        <Select label="Week" options={WEEKS} value={week ?? ""} onChange={setWeek} />
        <Segmented label="Position" options={["QB", "RB", "WR", "TE"]} value={pos} onChange={setPos} />
        <Segmented label="Red zone window" options={WINDOW_OPTIONS} value={win} onChange={setWin} />
      </div>
      <p className="hint">
        Stats use games <b>before</b> week {data?.week ?? week}. Green = better for the offense's {pos}s. Rank 1 = defense that
        allows the most. Hover a score to see how it was built.
      </p>
      <Status loading={loading && !data} error={error} />
      {data && <DataTable columns={columns} rows={rows} initialSort={{ key: "score", dir: "desc" }} />}
    </section>
  );
}
