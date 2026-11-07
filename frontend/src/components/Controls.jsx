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

export const WEEKS = Array.from({ length: 18 }, (_, i) => ({ value: String(i + 1), label: `Week ${i + 1}` }));

export function Status({ loading, error }) {
  if (error) return <div className="notice error">Couldn't load data: {String(error.message || error)}</div>;
  if (loading) return <div className="notice">Loading…</div>;
  return null;
}
