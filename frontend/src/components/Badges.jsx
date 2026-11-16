/** Small shared chips: league rank and injury status. */

/** Rank chip: 1 (green) = most in the league, 32 (red) = least. */
export function Rank({ rank }) {
  if (rank == null) return null;
  const hue = Math.round((1 - (rank - 1) / 31) * 130);
  return (
    <span className="rank" style={{ background: `hsl(${hue} 70% var(--heat-l) / var(--heat-a))` }}>
      {rank}
    </span>
  );
}

const STATUS_SHORT = {
  Questionable: "Q",
  Doubtful: "D",
  Out: "OUT",
  "Reserve/IR": "IR",
  "Reserve/PUP": "PUP",
  Suspended: "SUS",
  Inactive: "INA",
  "Did not practice": "DNP",
};

const OUT_STATUSES = ["Out", "Doubtful", "Reserve/IR", "Reserve/PUP", "Suspended", "Inactive"];

export function StatusBadge({ status, injury, source }) {
  if (!status) return null;
  const cls = OUT_STATUSES.includes(status) ? "out" : "flag";
  return (
    <span className={`status-badge ${cls}`} title={`${status}${injury ? ` (${injury})` : ""}${source ? ` · source: ${source}` : ""}`}>
      {STATUS_SHORT[status] || status}
    </span>
  );
}
