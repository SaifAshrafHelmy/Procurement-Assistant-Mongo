/** Formatting helpers shared by the visualizations. */

const CURRENCY_HINT = /(spend|price|cost|amount|total|value)/i;

export function prettifyKey(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\bid\b/i, "")
    .trim()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatValue(key: string, v: unknown): string {
  if (typeof v !== "number") return v == null ? "—" : String(v);
  if (CURRENCY_HINT.test(key)) {
    return v.toLocaleString(undefined, {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: 0,
    });
  }
  if (Number.isInteger(v)) return v.toLocaleString();
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

const SCALES: [number, string][] = [
  [1e12, "trillion"],
  [1e9, "billion"],
  [1e6, "million"],
  [1e3, "thousand"],
];

/** Plain-English reading of a big number, e.g. 151243580498 -> "$151.2 billion",
 *  346018 -> "346 thousand". Returns null for small numbers (already readable). */
export function humanize(key: string, v: unknown): string | null {
  if (typeof v !== "number" || !Number.isFinite(v)) return null;
  const abs = Math.abs(v);
  if (abs < 10_000) return null;
  const prefix = CURRENCY_HINT.test(key) ? "$" : "";
  const sign = v < 0 ? "-" : "";
  for (const [factor, name] of SCALES) {
    if (abs >= factor) {
      const num = (abs / factor).toLocaleString(undefined, { maximumFractionDigits: 1 });
      return `${sign}${prefix}${num} ${name}`;
    }
  }
  return null;
}

/** Turn a group `_id` into a readable label (handles {year, quarter} etc.). */
export function labelFromId(id: unknown): string {
  if (id == null) return "Total";
  if (typeof id === "object") {
    const o = id as Record<string, unknown>;
    if ("year" in o && "quarter" in o) return `${o.year} Q${Math.round(Number(o.quarter))}`;
    if ("year" in o && "month" in o) {
      return `${o.year}-${String(o.month).padStart(2, "0")}`;
    }
    return Object.values(o)
      .map((x) => String(x))
      .join(" / ");
  }
  return String(id);
}
