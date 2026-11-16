import { vi } from "vitest";

/** Replace global fetch with a router: { "status": body | (url) => body, ... } keyed by API path. */
export function mockApi(routes) {
  const fetchMock = vi.fn(async (input) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace(/^\/api\//, "");
    if (!(path in routes)) return { ok: false, status: 404, text: async () => "not mocked", json: async () => ({}) };
    const body = typeof routes[path] === "function" ? routes[path](url) : routes[path];
    if (body instanceof Error) throw body;
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const STATUS = {
  season: 2026, default_season: 2026, latest_week: 9, next_week: 10, current_week: 10, next_week_opens: "2026-11-17", ingest_running: false,
  sources: [{ source: "pbp", last_success: "2026-11-06 07:00:00", last_status: "success", last_error: null }],
};

const metrics = (offRank) =>
  ["rz_drives_pg", "rz_td_pct", "rz_att_pg", "rz_tar_pg", "qb_usage", "rb_usage", "wr_usage", "te_usage"].map((key) => ({
    key, label: key, off: 0.5, off_rank: offRank, def: 0.4, def_rank: 33 - offRank,
  }));

const side = (team, opp, home) => ({
  team, opp, home, implied_pts: home ? 24.5 : 21.0, spread: home ? -3.5 : 3.5,
  metrics: metrics(home ? 2 : 31),
  positions: ["QB", "RB", "WR", "TE"].map((pos) => ({
    pos, score: 62, score_parts: { implied_pts: 70 }, team_usage: 3.1, opp_allowed: 2.9,
    opp_yahoo_pts_against: 20.1, opp_yahoo_rank: 5,
  })),
  players: [{ player_id: `${team}-1`, player_name: `${team} Runner`, position: "RB", rz_att: 12, rz_tar: 3,
              rz_rush_td: 4, rz_rec_td: 1, rz_opp_share: 0.4 }],
});

export function h2hPayload(away = "BUF", home = "MIN") {
  const game_id = `2026_10_${away}_${home}`;
  return {
    season: 2026, week: 10,
    games: [
      { game_id: "2026_10_BUF_MIN", away_team: "BUF", home_team: "MIN" },
      { game_id: "2026_10_LA_WAS", away_team: "LA", home_team: "WAS" },
    ],
    game: { game_id, away_team: away, home_team: home, gameday: "2026-11-15", gametime: "13:00",
            away_score: null, home_score: null, spread_line: 3.5, total_line: 45.5, roof: "dome", stadium: "Stadium" },
    sides: [side(away, home, false), side(home, away, true)],
    td_outlook: {
      teams: [{ team: away, exp_tds: 2.4, exp_rz_tds: 1.9, exp_long_tds: 0.5, source: "vegas" },
              { team: home, exp_tds: 2.9, exp_rz_tds: 2.3, exp_long_tds: 0.6, source: "vegas" }],
      players: [{ player_id: "p1", player_name: "Top Scorer", team: home, opp: away, position: "RB",
                  status: "Questionable", injury: "Ankle", joined_from: "IND",
                  td_prob: 0.61, exp_tds: 0.94, rz_att_pg: 3.2, rz_tar_pg: 0.5, rz_share: 0.4,
                  yard_share: 0.3, matchup_factor: 1.1, tds: 7 }],
      injuries: [
        { player_id: "p9", player_name: "Hurt Receiver", team: away, opp: home, position: "WR", status: "Out",
          injury: "Hamstring", practice: "Did not practice", excluded: true, usual_rz_share: 0.2,
          usual_yard_share: 0.25, games_played: 8, games: 8, tds: 5 },
        { player_id: "p1", player_name: "Top Scorer", team: home, opp: away, position: "RB", status: "Questionable",
          injury: "Ankle", practice: "Limited", excluded: false, usual_rz_share: 0.4,
          usual_yard_share: 0.3, games_played: 8, games: 8, tds: 7 },
      ],
    },
  };
}
