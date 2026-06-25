import { formatValue, humanize, prettifyKey } from "../format";
import type { Stat } from "../viz";

/** Prominent single-number answer (counts, totals, averages). */
export function StatCard({ stat }: { stat: Stat }) {
  const human = humanize(stat.key, stat.value);
  return (
    <div className="stat-card">
      <div className="stat-value">{formatValue(stat.key, stat.value)}</div>
      {human && <div className="stat-human">≈ {human}</div>}
      {stat.caption && <div className="stat-caption">{stat.caption}</div>}
      <div className="stat-label">{prettifyKey(stat.key)}</div>
    </div>
  );
}
