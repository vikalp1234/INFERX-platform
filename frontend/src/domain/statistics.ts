/** Same rules and strings as backend/app/domain/benchmarks/statistics.py (cross-checked with the
 * same golden vectors). Used for demo data and tests; live values always come from the API. */
import type { PercentileResult } from "./benchmark";

export const PERCENTILE_METHOD = "linear interpolation between order statistics (type 7)";
export const MIN_SAMPLES = { p50: 5, p95: 20, p99: 100 } as const;
const FRACTIONS = { p50: 0.5, p95: 0.95, p99: 0.99 } as const;
const MIN_OUTLIER_SAMPLES = 8;

export function percentile(sorted: readonly number[], p: number): number {
  if (sorted.length === 0) throw new RangeError("percentile of an empty sample");
  if (!(p >= 0 && p <= 1)) throw new RangeError("p must be between 0 and 1");
  const h = (sorted.length - 1) * p;
  const lower = Math.floor(h);
  const fraction = h - lower;
  if (fraction === 0) return sorted[lower] as number;
  return (sorted[lower] as number) * (1 - fraction) + (sorted[lower + 1] as number) * fraction;
}

const present = (values: readonly (number | null)[]): number[] =>
  values.filter((v): v is number => v !== null && Number.isFinite(v)).sort((a, b) => a - b);

export function percentileResults(values: readonly (number | null)[]): Record<"p50" | "p95" | "p99", PercentileResult> {
  const sorted = present(values);
  const n = sorted.length;
  const out = {} as Record<"p50" | "p95" | "p99", PercentileResult>;
  for (const key of ["p50", "p95", "p99"] as const) {
    const requiredN = MIN_SAMPLES[key];
    out[key] = n >= requiredN ? { value: percentile(sorted, FRACTIONS[key]), n, requiredN, reason: null } : { value: null, n, requiredN, reason: "insufficient_samples" };
  }
  return out;
}

/** Count outside [Q1 - 1.5 IQR, Q3 + 1.5 IQR]; null below 8 samples. Counted, never removed. */
export function outlierCount(values: readonly (number | null)[]): number | null {
  const sorted = present(values);
  if (sorted.length < MIN_OUTLIER_SAMPLES) return null;
  const q1 = percentile(sorted, 0.25);
  const q3 = percentile(sorted, 0.75);
  const spread = 1.5 * (q3 - q1);
  return sorted.filter((v) => v < q1 - spread || v > q3 + spread).length;
}
