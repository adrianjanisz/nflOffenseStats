import { useCallback, useEffect, useState } from "react";
import { api, refreshData } from "./api.js";
import { Select } from "./components/Controls.jsx";
import Matchups from "./pages/Matchups.jsx";
import RedZone from "./pages/RedZone.jsx";
import HeadToHead from "./pages/HeadToHead.jsx";

const TABS = [
  { id: "h2h", label: "Head-to-Head", Page: HeadToHead },
  { id: "matchups", label: "Matchups", Page: Matchups },
  { id: "redzone", label: "Red Zone", Page: RedZone },
];

function lastUpdated(status) {
  const times = (status?.sources || []).map((s) => s.last_success).filter((t) => t && t !== "None" && t !== "NaT");
  if (!times.length) return "never";
  return times.sort()[0].slice(0, 16);
}

export default function App() {
  const [tab, setTab] = useState("h2h");
  const [season, setSeason] = useState(null);
  const [status, setStatus] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [error, setError] = useState(null);

  const loadStatus = useCallback(
    () =>
      api("status", season ? { season } : {})
        .then((s) => {
          setStatus(s);
          setError(null);
          if (!season) setSeason(s.default_season);
          return s;
        })
        .catch((e) => setError(e)),
    [season]
  );

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  // While an ingest runs, poll status; reload the page data when it finishes.
  useEffect(() => {
    if (!status?.ingest_running) return;
    const id = setInterval(async () => {
      const s = await loadStatus();
      if (s && !s.ingest_running) setReloadKey((k) => k + 1);
    }, 3000);
    return () => clearInterval(id);
  }, [status?.ingest_running, loadStatus]);

  const onRefresh = async () => {
    try {
      await refreshData(season);
      setStatus((s) => ({ ...s, ingest_running: true }));
    } catch (e) {
      setError(e);
    }
  };

  const failed = (status?.sources || []).filter((s) => s.last_status === "error");
  const { Page } = TABS.find((t) => t.id === tab);
  const seasons = status ? [0, 1, 2].map((d) => String(status.default_season - d)) : [];

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>NFL Matchup Analyzer</h1>
          <span className="muted">Red zone usage × fantasy points allowed</span>
        </div>
        <nav className="tabs">
          {TABS.map((t) => (
            <button key={t.id} className={t.id === tab ? "active" : ""} onClick={() => setTab(t.id)}>
              {t.label}
            </button>
          ))}
        </nav>
        <div className="data-status">
          {status && (
            <Select label="Season" options={seasons} value={String(season)} onChange={(v) => setSeason(Number(v))} />
          )}
          <span className="muted small">
            Data as of {lastUpdated(status)}
            {status?.latest_week ? ` · through week ${status.latest_week}` : ""}
          </span>
          <button className="primary" onClick={onRefresh} disabled={!season || status?.ingest_running}>
            {status?.ingest_running ? "Refreshing…" : "Refresh data"}
          </button>
        </div>
      </header>

      {error && <div className="notice error">Backend unavailable: {String(error.message || error)}. Is it running on :8000?</div>}
      {failed.length > 0 && (
        <div className="notice warn">
          Last refresh failed for {failed.map((f) => f.source).join(", ")}, so older data is shown.{" "}
          <span className="muted small">{failed[0].last_error}</span>
        </div>
      )}
      {status && !status.sources.length && (
        <div className="notice warn">No data for {season} yet. Click “Refresh data” to download it (takes about 30 seconds).</div>
      )}

      <main>{season && <Page key={season} season={season} status={status} reloadKey={reloadKey} />}</main>

      <footer className="muted small">
        Play-by-play and player stats from{" "}
        <a href="https://github.com/nflverse/nflverse-data" target="_blank" rel="noreferrer">
          nflverse
        </a>
        . Season points-against from Yahoo Fantasy.
      </footer>
    </div>
  );
}
