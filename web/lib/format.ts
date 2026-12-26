export const inr = (x: number | null | undefined) =>
  x == null ? "n/a" : "Rs " + x.toLocaleString("en-IN", { maximumFractionDigits: 0 });
export const pct = (x: number | null | undefined, d = 1) =>
  x == null ? "n/a" : (x >= 0 ? "+" : "") + (x * 100).toFixed(d) + "%";
export const plainPct = (x: number | null | undefined, d = 1) =>
  x == null ? "n/a" : (x * 100).toFixed(d) + "%";
export const tone = (x: number | null | undefined) =>
  x == null ? "text-ink-2" : x >= 0 ? "text-success-text" : "text-danger-text";
export const when = (ts: string) => ts.slice(0, 16).replace("T", " ");
export const day = (ts: string) => ts.slice(0, 10);

export function isWeights(x: unknown): x is Record<string, number> {
  return typeof x === "object" && x !== null && !Array.isArray(x)
    && Object.values(x).length > 0 && Object.values(x).every((v) => typeof v === "number");
}

/** Target weights from a decision event: {targets, train_rows, candidates} or a bare weights map. */
export function targetsOf(detail: unknown): Record<string, number> | null {
  if (isWeights(detail)) return detail;
  const t = (detail as { targets?: unknown } | null)?.targets;
  return isWeights(t) ? t : null;
}
