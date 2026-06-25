import type { ChatResponse } from "../types";
import { extractSeries, extractStat } from "../viz";
import { BarChart } from "./BarChart";
import { StatCard } from "./StatCard";

/**
 * Picks the most useful visualization for a result set and renders it inline
 * with the answer: a stat card for single numbers, a bar chart for rankings or
 * time buckets. Falls back to nothing (the full table lives in the panel).
 */
export function ResultViz({ meta }: { meta: ChatResponse }) {
  const results = meta.results ?? [];
  if (!results.length) return null;

  const stat = extractStat(results);
  if (stat) {
    return (
      <div className="viz">
        <StatCard stat={stat} />
      </div>
    );
  }

  const series = extractSeries(results);
  if (series) {
    return (
      <div className="viz">
        <BarChart data={series} />
      </div>
    );
  }

  return null;
}
