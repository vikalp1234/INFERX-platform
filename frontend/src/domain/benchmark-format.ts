import type { BenchmarkMetricKey, MetricComparison, MetricSummary } from "./benchmark";

const UNITS: Record<BenchmarkMetricKey, string> = { ttft_ms: "ms", tpot_ms: "ms", decode_tps: "tok/s", total_ms: "ms" };

export const metricUnit = (key: BenchmarkMetricKey): string => UNITS[key];

const num = (v: number): string =>
  new Intl.NumberFormat("en-US", { minimumFractionDigits: Math.abs(v) < 1000 ? 1 : 0, maximumFractionDigits: Math.abs(v) < 1000 ? 1 : 0 }).format(v);
const stat = (v: number | null): string => (v === null || !Number.isFinite(v) ? "n/a" : num(v));

/** Always includes n. Statistics are n/min/mean/median/max only. */
export function formatSummary(s: MetricSummary, unit: string): string {
  if (s.n === 0) return "n=0 · no values";
  return `n=${s.n} · min ${stat(s.min)} · mean ${stat(s.mean)} · median ${stat(s.median)} · max ${stat(s.max)} ${unit}`;
}

/** A signed delta with percent; never Infinity or NaN. */
export function deltaText(c: MetricComparison): string {
  if (c.delta === null || !Number.isFinite(c.delta)) return "n/a";
  const sign = c.delta > 0 ? "+" : "";
  const percent = c.deltaPercent === null || !Number.isFinite(c.deltaPercent) ? "n/a" : `${c.deltaPercent > 0 ? "+" : ""}${c.deltaPercent.toFixed(1)}%`;
  return `${sign}${num(c.delta)} ${metricUnit(c.metric)} (${percent})`;
}

/** "p50 70.2 · p95 n/a (insufficient samples: 12 of 20 needed) · p99 … ms". An insufficient
 * percentile is never rendered as a number. */
export function formatPercentiles(s: MetricSummary, unit: string): string {
  const parts = (["p50", "p95", "p99"] as const).map((key) => {
    const r = s.percentiles[key];
    if (r.value !== null && Number.isFinite(r.value)) return `${key} ${num(r.value)}`;
    if (r.reason === "insufficient_samples") return `${key} n/a (insufficient samples: ${r.n} of ${r.requiredN} needed)`;
    return `${key} n/a`;
  });
  return `${parts.join(" · ")} ${unit}`;
}
