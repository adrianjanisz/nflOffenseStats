import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { h2hPayload, mockApi, STATUS } from "./helpers.js";
import { clearApiCache } from "../useApi.js";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  clearApiCache(); // each test starts with no cached responses
});

test("opens on Head-to-Head with logos on the outside of each team", async () => {
  mockApi({ status: STATUS, headtohead: h2hPayload() });
  render(<App />);

  const header = await screen.findByText("BUF", { selector: ".gh-abbr" });
  const card = header.closest(".game-header");
  const logos = within(card).getAllByRole("img");
  expect(logos.map((i) => i.getAttribute("alt"))).toEqual(["BUF logo", "MIN logo"]);
  expect(logos[0].getAttribute("src")).toMatch(/\/buf\.png$/);
  expect(card.querySelector(".gh-team.right .gh-abbr").textContent).toBe("MIN");

  expect(screen.getByRole("heading", { name: "BUF offense vs MIN defense" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "MIN offense vs BUF defense" })).toBeTruthy();
  expect(screen.getByText("BUF Runner")).toBeTruthy();

  const outlook = screen.getByRole("heading", { name: "Anytime TD Outlook" }).closest(".td-outlook");
  expect(within(outlook).getAllByText("Top Scorer")).toHaveLength(2); // ranked + on the injury list
  expect(within(outlook).getByText("61%")).toBeTruthy();
  expect(within(outlook).getByText(/2\.9 projected TDs/)).toBeTruthy();
  expect(within(outlook).getAllByText("Q")[0].getAttribute("title")).toMatch(/^Questionable \(Ankle\)/);
  expect(within(outlook).getByText("from IND").getAttribute("title")).toMatch(/Joined from IND/); // traded player

  // Players who are out are listed under the ranking, not in it.
  const injuryTable = within(outlook).getByText("Hurt Receiver").closest("table");
  expect(within(injuryTable).getByText(/Out · not in ranking/)).toBeTruthy();
  expect(within(injuryTable).getByText(/Questionable · still ranked/)).toBeTruthy();
  expect(within(injuryTable).getByText("Hamstring")).toBeTruthy();
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(
    expect.arrayContaining(["Head-to-Head", "Fantasy Matchups"])
  );
});

test("only the current week is offered", async () => {
  const fetchMock = mockApi({ status: STATUS, headtohead: h2hPayload() });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });

  expect(screen.getByText("Week 10")).toBeTruthy();
  expect(screen.getByText(/Week 11 opens/)).toBeTruthy();
  expect(screen.queryByRole("combobox", { name: "Week" })).toBeNull(); // no week picker
  const h2hCalls = fetchMock.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith("/api/headtohead"));
  expect(h2hCalls.at(-1)).toContain("week=10");
});

test("picking another game requests it and maps ESPN logo codes", async () => {
  const fetchMock = mockApi({
    status: STATUS,
    headtohead: (url) => (url.searchParams.get("game_id") === "2026_10_LA_WAS" ? h2hPayload("LA", "WAS") : h2hPayload()),
  });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });

  fireEvent.change(screen.getByLabelText("Game"), { target: { value: "2026_10_LA_WAS" } });

  const away = await screen.findByAltText("LA logo");
  expect(away.getAttribute("src")).toMatch(/\/lar\.png$/);
  expect(screen.getByAltText("WAS logo").getAttribute("src")).toMatch(/\/wsh\.png$/);
  expect(fetchMock.mock.calls.some(([u]) => String(u).includes("game_id=2026_10_LA_WAS"))).toBe(true);
});

test("Matchups grid shows a score for every position and opens a game on click", async () => {
  const grid = {
    season: 2026, week: 10,
    rows: [
      { game_id: "2026_10_LA_WAS", team: "LA", opp: "WAS", home: false, implied_pts: 25.5, team_score: null,
        QB: 71, RB: 64, WR: 88, TE: 40, WR_parts: { implied_pts: 90, team_pos_fp_pg: 95 } },
      { game_id: "2026_10_LA_WAS", team: "WAS", opp: "LA", home: true, implied_pts: 20.0, team_score: null,
        QB: 35, RB: 52, WR: 47, TE: 61 },
    ],
  };
  const fetchMock = mockApi({
    status: STATUS,
    "matchups/grid": grid,
    headtohead: (url) => (url.searchParams.get("game_id") === "2026_10_LA_WAS" ? h2hPayload("LA", "WAS") : h2hPayload()),
  });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });
  expect(screen.queryByRole("button", { name: "Red Zone" })).toBeNull(); // tab removed

  fireEvent.click(screen.getByRole("button", { name: "Fantasy Matchups" }));
  const table = (await screen.findByText("88")).closest("table");
  const headers = within(table).getAllByRole("columnheader").map((h) => h.textContent);
  expect(headers).toEqual(expect.arrayContaining(["Team", "Opp", "Implied pts", "QB", "RB", "WR", "TE"]));
  expect(within(table).getByText("88").getAttribute("title")).toMatch(/Vegas implied points: 90/);

  fireEvent.click(within(table).getByText("@ WAS"));
  expect(await screen.findByText("LA", { selector: ".gh-abbr" })).toBeTruthy();
  expect(fetchMock.mock.calls.some(([u]) => String(u).includes("game_id=2026_10_LA_WAS"))).toBe(true);
});

test("shows a clear message when the backend is down", async () => {
  mockApi({ status: new Error("connection refused") });
  render(<App />);
  expect(await screen.findByText(/Backend unavailable/)).toBeTruthy();
});

test("Update injuries refreshes only Sleeper's live statuses", async () => {
  const fetchMock = mockApi({ status: STATUS, headtohead: h2hPayload(), refresh: { started: true, sources: ["sleeper"] } });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });

  fireEvent.click(screen.getByRole("button", { name: /Update injuries/ }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([u, opts]) => String(u) === "/api/refresh?season=2026&sources=sleeper" && opts?.method === "POST")).toBe(true)
  );
});

test("Moneyline view shows Vegas odds and team stats for every game this week", async () => {
  const team = (t, ml, p, rank) => ({
    team: t, moneyline: ml, decimal_odds: ml == null ? null : ml > 0 ? 1 + ml / 100 : 1 + 100 / -ml, win_prob: p, implied_pts: 24, score: null,
    qb: { name: `${t} QB`, status: t === "MIN" ? "Questionable" : null, injury: "Knee" },
    stats: { record: "6-3", last3: "W W L", ppg: 27.1, ppg_rank: rank, off_epa: 0.12, off_epa_rank: rank, def_epa_rank: 5 },
  });
  const fetchMock = mockApi({
    status: STATUS,
    headtohead: h2hPayload(),
    moneyline: {
      season: 2026, week: 10,
      games: [
        { game_id: "g1", gameday: "2026-11-15", gametime: "13:00", spread_line: 3.5, total_line: 45.5,
          away: team("BUF", 150, 0.39, 2), home: team("MIN", -175, 0.61, 14) },
        { game_id: "g2", gameday: "2026-11-15", gametime: "16:25", spread_line: null, total_line: null,
          away: { ...team("LA", null, null, 3), implied_pts: null }, home: { ...team("WAS", null, null, 20), implied_pts: null } },
      ],
    },
  });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });

  fireEvent.click(screen.getByRole("button", { name: "Moneyline" }));
  expect(await screen.findByText("2.50")).toBeTruthy(); // decimal odds (+150)
  expect(screen.getByText("1.57")).toBeTruthy(); // -175
  expect(screen.getByText("2.50").getAttribute("title")).toMatch(/American \+150/);
  expect(screen.getByText("39%")).toBeTruthy();
  expect(screen.getByText("No Vegas line yet for this game.")).toBeTruthy();
  expect(screen.getAllByText("Offense rank")).toHaveLength(2);
  expect(screen.getByText("MIN QB").parentElement.querySelector(".status-badge").textContent).toBe("Q");
  expect(screen.queryByLabelText("Game")).toBeNull(); // no single-game picker in this view
  expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith("/api/moneyline"))).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "TD Scorers" }));
  expect(await screen.findByRole("heading", { name: "Anytime TD Outlook" })).toBeTruthy();
});


test("switching views reuses loaded data instead of fetching again", async () => {
  const fetchMock = mockApi({ status: STATUS, headtohead: h2hPayload(), moneyline: { season: 2026, week: 10, games: [] } });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });
  const calls = (path) => fetchMock.mock.calls.filter(([u]) => String(u).startsWith(`/api/${path}`)).length;

  fireEvent.click(screen.getByRole("button", { name: "Moneyline" }));
  await waitFor(() => expect(calls("moneyline")).toBe(1));
  const h2hBefore = calls("headtohead");

  fireEvent.click(screen.getByRole("button", { name: "TD Scorers" }));
  expect(screen.getByText("BUF", { selector: ".gh-abbr" })).toBeTruthy(); // shown right away, no "Loading…"
  fireEvent.click(screen.getByRole("button", { name: "Moneyline" }));
  fireEvent.click(screen.getByRole("button", { name: "TD Scorers" }));
  expect(calls("headtohead")).toBe(h2hBefore);
  expect(calls("moneyline")).toBe(1);
});
