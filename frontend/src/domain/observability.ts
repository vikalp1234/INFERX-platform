/** Process-local metrics from the backend. Counts, gauges and distributions only: nothing here
 * can hold prompt, dataset or generated text. Everything resets when the server restarts. */

export type Labels = Readonly<Record<string, string>>;

export interface MetricSeries {
  name: string;
  labels: Labels;
  value: number;
}

export interface Quantile {
  /** Upper bound of the histogram bucket holding the quantile, or null (see `reason`). */
  value: number | null;
  n: number;
  requiredN: number;
  reason: "insufficient_samples" | "above_range" | null;
}

export interface HistogramBucket {
  /** Bucket upper bound; `count` is cumulative. */
  le: number;
  count: number;
}

export interface HistogramSeries {
  name: string;
  labels: Labels;
  count: number;
  sum: number;
  buckets: HistogramBucket[];
  p50: Quantile;
  p95: Quantile;
  p99: Quantile;
  method: string;
}

export interface ObservabilitySummary {
  startedAt: Date;
  uptimeS: number;
  counters: MetricSeries[];
  gauges: MetricSeries[];
  histograms: HistogramSeries[];
  internalErrors: number;
  source: "live" | "demo";
}

export interface FailureEvent {
  time: Date;
  requestId: string;
  route: string;
  method: string;
  status: number;
  errorCode: string | null;
  durationMs: number;
}

export interface FailureEventPage {
  items: FailureEvent[];
  dropped: number;
  capacity: number;
  source: "live" | "demo";
}

const matches = (labels: Labels, where: Labels): boolean => Object.entries(where).every(([k, v]) => labels[k] === v);

export function counterTotal(s: ObservabilitySummary, name: string, where: Labels = {}): number {
  return s.counters.filter((c) => c.name === name && matches(c.labels, where)).reduce((sum, c) => sum + c.value, 0);
}

export function histogramFor(s: ObservabilitySummary, name: string, labels: Labels = {}): HistogramSeries | null {
  return s.histograms.find((h) => h.name === name && matches(h.labels, labels)) ?? null;
}

/** A quantile as text. A null value is explained, never shown as a number. */
export function quantileText(q: Quantile, unit: string): string {
  if (q.value !== null) return `≤ ${q.value} ${unit}`;
  if (q.reason === "insufficient_samples") return `n/a (insufficient samples: ${q.n} of ${q.requiredN} needed)`;
  if (q.reason === "above_range") return "n/a (above the largest bucket)";
  return "n/a";
}

/** 4xx and 5xx over all finished requests; requests the client abandoned are left out of both. */
export function errorRate(s: ObservabilitySummary): { errors: number; total: number; rate: number | null } {
  const of = (cls: string) => counterTotal(s, "http_requests_total", { status_class: cls });
  const errors = of("4xx") + of("5xx");
  const total = of("2xx") + of("3xx") + errors;
  return { errors, total, rate: total === 0 ? null : errors / total };
}

export const STATUS_CLASSES = ["2xx", "3xx", "4xx", "5xx", "aborted"] as const;

export function statusBreakdown(s: ObservabilitySummary): { statusClass: (typeof STATUS_CLASSES)[number]; count: number }[] {
  return STATUS_CLASSES.map((statusClass) => ({ statusClass, count: counterTotal(s, "http_requests_total", { status_class: statusClass }) }));
}

/** Failed inferences by stable error code, most frequent first, then by code. */
export function errorCodeBreakdown(s: ObservabilitySummary): { code: string; count: number }[] {
  const byCode = new Map<string, number>();
  for (const c of s.counters) {
    if (c.name !== "inference_total" || c.labels["outcome"] !== "failed") continue;
    const code = c.labels["error_code"] ?? "internal_error";
    byCode.set(code, (byCode.get(code) ?? 0) + c.value);
  }
  return [...byCode.entries()].map(([code, count]) => ({ code, count })).sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));
}
