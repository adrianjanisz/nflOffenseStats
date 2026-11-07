// Matchup score inputs (see backend/app/analysis/matchups.py SCORE_WEIGHTS), shown when hovering a score.
export const SCORE_PARTS = {
  implied_pts: { label: "Vegas implied points", weight: 35 },
  team_pos_fp_pg: { label: "Team's own fantasy pts at position", weight: 30 },
  team_pos_rz_opps_pg: { label: "Team red zone usage", weight: 15 },
  opp_fpa_adj_pg: { label: "Opp FPA allowed (opponent-adjusted)", weight: 10 },
  opp_rz_drives_allowed_pg: { label: "Opp red zone drives allowed", weight: 10 },
};

/** Tooltip text: each input's percentile (0-100) and its weight. */
export function scoreTooltip(parts) {
  if (!parts) return "";
  return Object.entries(parts)
    .map(([k, v]) => {
      const p = SCORE_PARTS[k];
      return `${p ? p.label : k}: ${v ?? "–"}${p ? `  (weight ${p.weight}%)` : ""}`;
    })
    .join("\n");
}
