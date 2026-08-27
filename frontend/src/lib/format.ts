/**
 * Formatting helpers.
 *
 * Cricket has its own display conventions -- a null average shows as an em dash,
 * not "0" or "N/A"; large run totals get thousands separators; overs are already
 * strings from the API. Centralising these keeps every stat rendered the same
 * way across the app.
 */

/** A metric the API returned as null (unqualified / undefined) renders as a dash. */
export function stat(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toLocaleString("en-IN", {
    minimumFractionDigits: Number.isInteger(value) ? 0 : digits,
    maximumFractionDigits: digits,
  });
}

/** Integers with thousands separators; null -> dash. */
export function int(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return Math.round(value).toLocaleString("en-IN");
}

/** Compact form for hero numbers: 27,988 -> 28.0K, 1,240,000 -> 1.2M. */
export function compact(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

export function pct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${value.toFixed(digits)}%`;
}

export function probability(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
}

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function titleCase(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Result phrasing: "won by 24 runs", "won by 6 wickets", "tied", "no result". */
export function resultText(
  resultType: string,
  margin: number | null,
  winnerName: string | null,
): string {
  if (resultType === "no_result") return "No result";
  if (resultType === "tie") return winnerName ? `${winnerName} won (Super Over)` : "Tied";
  if (!winnerName) return "—";
  const unit = resultType === "runs" ? "run" : "wicket";
  const plural = margin === 1 ? unit : `${unit}s`;
  return margin != null ? `${winnerName} won by ${margin} ${plural}` : `${winnerName} won`;
}
