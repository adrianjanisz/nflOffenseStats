// All requests go through Vite's /api proxy to the FastAPI backend.
export async function api(path, params = {}) {
  const qs = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")
  ).toString();
  const res = await fetch(`/api/${path}${qs ? `?${qs}` : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

/** Start a refresh. `sources` limits it, e.g. "sleeper" to only update injury statuses (a few seconds). */
export async function refreshData(season, sources) {
  const qs = new URLSearchParams({ season, ...(sources ? { sources } : {}) });
  const res = await fetch(`/api/refresh?${qs}`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}
