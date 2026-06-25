import { formatValue } from "../format";
import type { SeriesResult } from "../viz";

/** Lightweight CSS bar chart for ranked / time-bucketed results. */
export function BarChart({ data }: { data: SeriesResult }) {
  const max = Math.max(...data.points.map((p) => Math.abs(p.value)), 1);
  return (
    <div className="bar-chart">
      {data.points.map((p, i) => (
        <div className="bar-row" key={i}>
          <div className="bar-head">
            <span className="bar-label" title={p.label}>
              {p.label}
            </span>
            <span className="bar-value">{formatValue(data.valueKey, p.value)}</span>
          </div>
          <div className="bar-track">
            <div
              className="bar-fill"
              style={{ width: `${Math.max(2, (Math.abs(p.value) / max) * 100)}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
