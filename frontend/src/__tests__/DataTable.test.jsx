import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import DataTable from "../components/DataTable.jsx";

afterEach(cleanup);

const columns = [
  { key: "team", label: "Team", align: "left" },
  { key: "val", label: "Value", heat: "high" },
];
const rows = [
  { team: "AAA", val: 2 },
  { team: "BBB", val: null },
  { team: "CCC", val: 9 },
];
const firstColumn = () => screen.getAllByRole("row").slice(1).map((r) => r.firstChild.textContent);

test("sorts by a column (desc, then asc) and keeps missing values last", () => {
  render(<DataTable columns={columns} rows={rows} />);
  expect(firstColumn()).toEqual(["AAA", "BBB", "CCC"]); // original order until a header is clicked

  fireEvent.click(screen.getByText("Value"));
  expect(firstColumn()).toEqual(["CCC", "AAA", "BBB"]);

  fireEvent.click(screen.getByText(/Value/));
  expect(firstColumn()).toEqual(["AAA", "CCC", "BBB"]);
});

test("shows a placeholder for missing values and for an empty table", () => {
  const { rerender } = render(<DataTable columns={columns} rows={rows} />);
  expect(screen.getAllByText("–")).toHaveLength(1);
  rerender(<DataTable columns={columns} rows={[]} />);
  expect(screen.getByText("No data")).toBeTruthy();
});
