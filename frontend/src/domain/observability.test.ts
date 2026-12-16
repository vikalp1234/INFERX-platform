import { describe, expect, it } from "vitest";
import { type HistogramSeries, type MetricSeries, type ObservabilitySummary, type Quantile, counterTotal, errorCodeBreakdown, errorRate, histogramFor, quantileText, statusBreakdown } from "./observability";

const q = (over: Partial<Quantile> = {}): Quantile => ({ value: 50, n: 30, requiredN: 5, reason: null, ...over });
const counter = (name: string, labels: Record<string, string>, value: number): MetricSeries => ({ name, labels, value });
const http = (status_class: string, value: number, route = "/health"): MetricSeries => counter("http_requests_total", { route, method: "GET", status_class }, value);
const hist = (name: string, labels: Record<string, string>): HistogramSeries => ({ name, labels, count: 1, sum: 1, buckets: [], p50: q(), p95: q(), p99: q(), method: "histogram_bucket_upper_bound" });
const summary = (over: Partial<ObservabilitySummary> = {}): ObservabilitySummary => ({
  startedAt: new Date("2026-12-16T00:00:00Z"),
  uptimeS: 10,
  counters: [],
  gauges: [],
  histograms: [],
  internalErrors: 0,
  source: "live",
  ...over,
});

describe("quantileText", () => {
  it("shows a value as an upper bound with its unit", () => {
    expect(quantileText(q({ value: 50 }), "ms")).toBe("≤ 50 ms");
  });
  it("explains an insufficient-samples null instead of showing a number", () => {
    expect(quantileText(q({ value: null, n: 3, requiredN: 5, reason: "insufficient_samples" }), "ms")).toBe("n/a (insufficient samples: 3 of 5 needed)");
  });
  it("explains an above-range null", () => {
    expect(quantileText(q({ value: null, reason: "above_range" }), "ms")).toBe("n/a (above the largest bucket)");
  });
  it("never invents a number for a null value without a reason", () => {
    expect(quantileText(q({ value: null, reason: null }), "ms")).toBe("n/a");
  });
});

describe("counterTotal", () => {
  const s = summary({ counters: [http("2xx", 3), http("4xx", 2), http("2xx", 5, "/v1/runs")] });
  it("sums every series of a name", () => expect(counterTotal(s, "http_requests_total")).toBe(10));
  it("filters by label values", () => {
    expect(counterTotal(s, "http_requests_total", { status_class: "2xx" })).toBe(8);
    expect(counterTotal(s, "http_requests_total", { status_class: "2xx", route: "/health" })).toBe(3);
  });
  it("is zero for an unknown name", () => expect(counterTotal(s, "nope")).toBe(0));
});

describe("histogramFor", () => {
  const s = summary({ histograms: [hist("ttft_ms", { kind: "generate" }), hist("ttft_ms", { kind: "stream" })] });
  it("finds by name and labels", () => expect(histogramFor(s, "ttft_ms", { kind: "stream" })?.labels).toEqual({ kind: "stream" }));
  it("is null when nothing matches", () => expect(histogramFor(s, "ttft_ms", { kind: "benchmark_run" })).toBeNull());
});

describe("errorRate", () => {
  it("is null when there are no requests", () => expect(errorRate(summary())).toEqual({ errors: 0, total: 0, rate: null }));
  it("counts 4xx and 5xx as errors and excludes aborted requests from the total", () => {
    const s = summary({ counters: [http("2xx", 6), http("4xx", 2), http("5xx", 2), http("aborted", 4)] });
    expect(errorRate(s)).toEqual({ errors: 4, total: 10, rate: 0.4 });
  });
});

describe("statusBreakdown", () => {
  it("lists every class in a fixed order, zero when absent", () => {
    const s = summary({ counters: [http("5xx", 1), http("2xx", 4)] });
    expect(statusBreakdown(s)).toEqual([
      { statusClass: "2xx", count: 4 },
      { statusClass: "3xx", count: 0 },
      { statusClass: "4xx", count: 0 },
      { statusClass: "5xx", count: 1 },
      { statusClass: "aborted", count: 0 },
    ]);
  });
});

describe("errorCodeBreakdown", () => {
  it("groups failed inferences by code, descending then by code", () => {
    const f = (code: string, v: number) => counter("inference_total", { kind: "generate", outcome: "failed", error_code: code }, v);
    const s = summary({ counters: [f("b_code", 2), f("a_code", 2), f("z_code", 5), counter("inference_total", { kind: "generate", outcome: "completed", error_code: "none" }, 9)] });
    expect(errorCodeBreakdown(s)).toEqual([
      { code: "z_code", count: 5 },
      { code: "a_code", count: 2 },
      { code: "b_code", count: 2 },
    ]);
  });
});
