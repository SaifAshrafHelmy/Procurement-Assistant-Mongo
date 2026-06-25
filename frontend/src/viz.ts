/** Heuristics that decide how to visualize query results. */

import { labelFromId } from "./format";
import type { JsonRecord } from "./types";

const VALUE_PREFERENCE =
  /(spend|total|count|sum|avg|average|amount|quantity|orders|value|price|number)/i;

export interface Series {
  label: string;
  value: number;
}

export interface SeriesResult {
  points: Series[];
  valueKey: string;
}

export interface Stat {
  value: number;
  key: string;
  caption: string | null;
}

function numericKeys(row: JsonRecord): string[] {
  return Object.keys(row).filter((k) => typeof row[k] === "number");
}

function pickValueKey(row: JsonRecord): string | null {
  const nums = numericKeys(row).filter((k) => k !== "_id");
  if (!nums.length) return null;
  return nums.find((k) => VALUE_PREFERENCE.test(k)) ?? nums[0];
}

/** A single-row result with exactly one number -> a big stat card. */
export function extractStat(results: JsonRecord[]): Stat | null {
  if (results.length !== 1) return null;
  const row = results[0];
  const nums = numericKeys(row).filter((k) => k !== "_id");
  if (nums.length !== 1) return null;
  const key = nums[0];

  let caption: string | null = null;
  if (typeof row["_id"] === "string") caption = row["_id"];
  else {
    const strKey = Object.keys(row).find((k) => k !== key && typeof row[k] === "string");
    if (strKey) caption = String(row[strKey]);
  }
  return { value: row[key] as number, key, caption };
}

/** A multi-row label+value result -> a bar chart. */
export function extractSeries(results: JsonRecord[], max = 12): SeriesResult | null {
  if (results.length < 2 || results.length > 40) return null;
  const valueKey = pickValueKey(results[0]);
  if (!valueKey) return null;

  const labelKey =
    "_id" in results[0] && results[0]["_id"] !== null
      ? "_id"
      : Object.keys(results[0]).find((k) => k !== valueKey && typeof results[0][k] === "string");
  if (!labelKey) return null;

  const points = results.slice(0, max).map((r) => ({
    label: labelFromId(labelKey === "_id" ? r["_id"] : r[labelKey]),
    value: Number(r[valueKey] ?? 0),
  }));
  if (points.some((p) => !Number.isFinite(p.value))) return null;
  return { points, valueKey };
}
