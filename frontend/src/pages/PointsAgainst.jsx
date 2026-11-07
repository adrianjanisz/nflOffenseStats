import { useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import DataTable, { fmt } from "../components/DataTable.jsx";
import { Segmented, Status } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";

// Yahoo column keys are "<group>_<label>" slugs from the page header.
const STAT_LABELS = {
  passing_yds: "Pass Yds", passing_td: "Pass TD", passing_int: "Int",
  rushing_att: "Rush Att", rushing_yds: "Rush Yds", rushing_td: "Rush TD",
  receiving_rec: "Rec", receiving_yds: "Rec Yds", receiving_td: "Rec TD", receiving_tgt: "Tgt",
  ret_td: "Ret TD", misc_2pt: "2PT", fum_lost: "Fum Lost",
  pts_vs: "Pts Allowed", tackles_sack: "Sack", tackles_safe: "Safety", turnovers_int: "Int",
  turnovers_fum_rec: "Fum Rec", td_td: "Def TD", misc_blk_kick: "Blk Kick", misc_xpr: "XP Ret",
};
const prettyStat = (k) =>
  STAT_LABELS[k] || k.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());

export default function PointsAgainst({ season, reloadKey }) {
  const [source, setSource] = useState("ours");
  const [pos, setPos] = useState("RB");
  const [mode, setMode] = useState("average");
  const [team, setTeam] = useState(null);

  const positions = source === "ours" ? ["QB", "RB", "WR", "TE"] : ["QB", "RB", "WR", "TE", "K", "DEF"];
  const activePos = positions.includes(pos) ? pos : "QB";

  const ours = useApi(source === "ours" ? "fpa/weekly" : "fpa/yahoo",
    source === "ours" ? { season, pos: activePos } : { season, pos: activePos, mode }, reloadKey);
  const rows = ours.data || [];

  const columns = useMemo(() => {
    if (source === "ours") {
      return [
        { key: "fpa_rank", label: "Rank" },
        { key: "team", label: "Defense", align: "left", fmt: (v) => <b>{v}</b> },
        { key: "games", label: "G" },
        { key: "fpa_pg", label: "FPA/g", heat: "high", fmt: fmt.n2 },
        { key: "fpa_recent_pg", label: "Last 4/g", heat: "high", fmt: fmt.n2 },
        { key: "fpa_recent_rank", label: "Last 4 rank" },
      ];
    }
    const statKeys = rows[0] ? Object.keys(rows[0].stats || {}) : [];
    return [
      { key: "rank", label: "Rank" },
      { key: "team", label: "Defense", align: "left", fmt: (v) => <b>{v}</b> },
      ...statKeys.map((k) => ({ key: `s_${k}`, label: prettyStat(k), fmt: fmt.n1 })),
      { key: "pts_against", label: "Pts Against", heat: "high", fmt: fmt.n2 },
    ];
  }, [source, rows]);

  const tableRows = useMemo(
    () =>
      source === "ours"
        ? rows
        : rows.map((r) => ({ ...r, ...Object.fromEntries(Object.entries(r.stats || {}).map(([k, v]) => [`s_${k}`, v])) })),
    [rows, source]
  );

  const chartData = useMemo(() => {
    if (source !== "ours" || !rows.length) return [];
    const byWeek = {};
    for (const r of rows)
      for (const w of r.weekly) {
        byWeek[w.week] ??= { week: w.week, total: 0, n: 0 };
        byWeek[w.week].total += w.fpa;
        byWeek[w.week].n += 1;
      }
    const sel = rows.find((r) => r.team === team);
    const selMap = Object.fromEntries((sel?.weekly || []).map((w) => [w.week, w.fpa]));
    return Object.values(byWeek)
      .sort((a, b) => a.week - b.week)
      .map((w) => ({ week: w.week, league: +(w.total / w.n).toFixed(2), team: selMap[w.week] ?? null }));
  }, [rows, team, source]);

  return (
    <section>
      <div className="controls">
        <Segmented
          label="Source"
          options={[
            { value: "ours", label: "Weekly (nflverse)" },
            { value: "yahoo", label: "Yahoo season" },
          ]}
          value={source}
          onChange={setSource}
        />
        <Segmented label="Position" options={positions} value={activePos} onChange={setPos} />
        {source === "yahoo" && (
          <Segmented
            label="Mode"
            options={[
              { value: "average", label: "Per game" },
              { value: "total", label: "Total" },
            ]}
            value={mode}
            onChange={setMode}
          />
        )}
      </div>
      <p className="hint">
        {source === "ours"
          ? "Fantasy points allowed, computed from nflverse player stats with Yahoo half-PPR scoring. Click a team to chart it week by week."
          : `Scraped from Yahoo's points-against page (season to date). Fetched ${rows[0]?.fetched_at?.slice(0, 16) ?? "–"}.`}
      </p>
      <Status loading={ours.loading && !ours.data} error={ours.error} />
      {source === "ours" && chartData.length > 0 && (
        <div className="chart">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={chartData} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="week" tick={{ fill: "var(--muted)", fontSize: 12 }} stroke="var(--border)" />
              <YAxis tick={{ fill: "var(--muted)", fontSize: 12 }} stroke="var(--border)" />
              <Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--border)" }} />
              <Legend />
              <Line dataKey="league" name="League avg" stroke="var(--muted)" strokeDasharray="4 4" dot={false} />
              {team && (
                <Line dataKey="team" name={`${team} allowed`} stroke="var(--accent)" strokeWidth={2} connectNulls={false} />
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      {ours.data && (
        <DataTable
          columns={columns}
          rows={tableRows}
          initialSort={{ key: source === "ours" ? "fpa_pg" : "pts_against", dir: "desc" }}
          onRowClick={source === "ours" ? (r) => setTeam(r.team) : undefined}
          selectedKey={team}
        />
      )}
    </section>
  );
}
