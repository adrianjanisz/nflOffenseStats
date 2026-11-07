import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { h2hPayload, mockApi, STATUS } from "./helpers.js";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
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
  expect(within(outlook).getByText("Top Scorer")).toBeTruthy();
  expect(within(outlook).getByText("61%")).toBeTruthy();
  expect(within(outlook).getByText(/2\.9 projected TDs/)).toBeTruthy();
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(
    expect.arrayContaining(["Head-to-Head", "Matchups", "Red Zone"])
  );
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

test("other tabs load their own data", async () => {
  const fetchMock = mockApi({
    status: STATUS,
    headtohead: h2hPayload(),
    matchups: { season: 2026, week: 10, pos: "RB", score_components: [], rows: [] },
    "redzone/teams": [],
    "redzone/players": [],
    schedule: [{ away_team: "BUF", home_team: "MIN" }],
  });
  render(<App />);
  await screen.findByText("BUF", { selector: ".gh-abbr" });

  fireEvent.click(screen.getByRole("button", { name: "Matchups" }));
  await screen.findByText("No data");
  expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith("/api/matchups"))).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Red Zone" }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith("/api/redzone/teams"))).toBe(true)
  );
});

test("shows a clear message when the backend is down", async () => {
  mockApi({ status: new Error("connection refused") });
  render(<App />);
  expect(await screen.findByText(/Backend unavailable/)).toBeTruthy();
});
