/** Small shared form controls. */

export function Segmented({ label, options, value, onChange }) {
  return (
    <div className="control">
      {label && <span className="control-label">{label}</span>}
      <div className="segmented" role="group" aria-label={label}>
        {options.map((o) => {
          const val = typeof o === "object" ? o.value : o;
          const text = typeof o === "object" ? o.label : o;
          return (
            <button key={String(val)} className={val === value ? "active" : ""} onClick={() => onChange(val)}>
              {text}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function Select({ label, options, value, onChange }) {
  return (
    <label className="control">
      <span className="control-label">{label}</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => {
          const val = typeof o === "object" ? o.value : o;
          const text = typeof o === "object" ? o.label : o;
          return (
            <option key={String(val)} value={val}>
              {text}
            </option>
          );
        })}
      </select>
    </label>
  );
}

export const WINDOW_OPTIONS = [
  { value: "", label: "Season" },
  { value: "3", label: "Last 3" },
  { value: "5", label: "Last 5" },
];

/**
 * The week isn't selectable: the app always shows the current NFL week (the only one with Vegas lines),
 * and the next week opens on Tuesday.
 */
export function WeekLabel({ status }) {
  const week = status?.current_week;
  let opens = null;
  if (status?.next_week_opens) {
    const d = new Date(`${status.next_week_opens}T12:00:00`);
    opens = d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  }
  return (
    <div className="control">
      <span className="control-label">Week</span>
      <div className="week-label" title="Only the current week is available: later weeks don't have Vegas lines yet">
        <b>{week ? `Week ${week}` : "–"}</b>
        {opens && <span className="muted small">Week {week + 1} opens {opens}</span>}
      </div>
    </div>
  );
}

export function Status({ loading, error }) {
  if (error) return <div className="notice error">Couldn't load data: {String(error.message || error)}</div>;
  if (loading) return <div className="notice">Loading…</div>;
  return null;
}
