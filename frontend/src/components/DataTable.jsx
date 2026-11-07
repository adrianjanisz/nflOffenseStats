import { useMemo, useState } from "react";

/**
 * Sortable table.
 * columns: [{ key, label, title?, fmt?(value,row), heat?: "high" | "low", align? }]
 *   heat "high": larger values shaded green (good), "low": smaller values shaded green.
 */
export default function DataTable({ columns, rows, initialSort, onRowClick, selectedKey, rowKey = "team" }) {
  const [sort, setSort] = useState(initialSort || { key: null, dir: "desc" });

  const ranges = useMemo(() => {
    const r = {};
    for (const c of columns) {
      if (!c.heat) continue;
      const vals = rows.map((row) => row[c.key]).filter((v) => typeof v === "number");
      if (vals.length) r[c.key] = [Math.min(...vals), Math.max(...vals)];
    }
    return r;
  }, [columns, rows]);

  const sorted = useMemo(() => {
    if (!sort.key) return rows;
    const dir = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const av = a[sort.key], bv = b[sort.key];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return (av > bv ? 1 : av < bv ? -1 : 0) * dir;
    });
  }, [rows, sort]);

  const toggle = (key) =>
    setSort((s) => (s.key === key ? { key, dir: s.dir === "desc" ? "asc" : "desc" } : { key, dir: "desc" }));

  const shade = (col, v) => {
    const range = ranges[col.key];
    if (!range || typeof v !== "number" || range[0] === range[1]) return undefined;
    let t = (v - range[0]) / (range[1] - range[0]);
    if (col.heat === "low") t = 1 - t;
    // t: 0 = bad (red) .. 1 = good (green)
    const hue = Math.round(t * 130);
    return { background: `hsl(${hue} 70% var(--heat-l) / var(--heat-a))` };
  };

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                title={c.title}
                onClick={() => toggle(c.key)}
                className={`${c.align === "left" ? "left" : ""} ${sort.key === c.key ? "sorted" : ""}`}
              >
                {c.label}
                {sort.key === c.key ? (sort.dir === "desc" ? " ▾" : " ▴") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, i) => (
            <tr
              key={row[rowKey] ?? i}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={`${onRowClick ? "clickable" : ""} ${selectedKey && row[rowKey] === selectedKey ? "selected" : ""}`}
            >
              {columns.map((c) => {
                const v = row[c.key];
                return (
                  <td key={c.key} style={shade(c, v)} className={c.align === "left" ? "left" : ""}>
                    {c.fmt ? c.fmt(v, row) : v ?? "–"}
                  </td>
                );
              })}
            </tr>
          ))}
          {!sorted.length && (
            <tr>
              <td colSpan={columns.length} className="empty">
                No data
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export const fmt = {
  n1: (v) => (v == null ? "–" : v.toFixed(1)),
  n2: (v) => (v == null ? "–" : v.toFixed(2)),
  pct: (v) => (v == null ? "–" : `${Math.round(v * 100)}%`),
  signed: (v) => (v == null ? "–" : v > 0 ? `+${v}` : `${v}`),
};
