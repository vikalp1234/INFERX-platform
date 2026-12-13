import { describe, expect, it } from "vitest";
import { type BenchmarkRequest, validateBenchmarkRequest } from "./benchmark";
import { deltaText, formatPercentiles, formatSummary } from "./benchmark-format";
import { percentileResults } from "./statistics";
import { DEFAULT_GENERATE_REQUEST } from "./generation";

const base = (o: { n: number; min: number | null; mean: number | null; median: number | null; max: number | null }) => ({ ...o, percentiles: percentileResults([]), outliers: null });

describe("formatSummary", () => {
  it("formats n, min, mean, median, max with the unit", () => {
    expect(formatSummary(base({ n: 3, min: 71.3, mean: 76.7, median: 76.2, max: 82.7 }), "ms")).toBe("n=3 · min 71.3 · mean 76.7 · median 76.2 · max 82.7 ms");
  });
  it("renders null statistics as n/a and n=0 as no values", () => {
    expect(formatSummary(base({ n: 1, min: 5, mean: 5, median: null, max: 5 }), "ms")).toContain("median n/a");
    expect(formatSummary(base({ n: 0, min: null, mean: null, median: null, max: null }), "ms")).toBe("n=0 · no values");
  });
});

describe("deltaText", () => {
  const base = { metric: "ttft_ms" as const, nA: 3, nB: 3, meanA: 10, meanB: 15, delta: 5, deltaPercent: 50 };
  it("shows a signed delta with percent", () => {
    expect(deltaText(base)).toBe("+5.0 ms (+50.0%)");
    expect(deltaText({ ...base, delta: -2.5, deltaPercent: -25 })).toBe("-2.5 ms (-25.0%)");
  });
  it("uses tok/s for decode throughput", () => {
    expect(deltaText({ ...base, metric: "decode_tps" })).toBe("+5.0 tok/s (+50.0%)");
  });
  it("shows n/a for a null percent and for a null delta, never Infinity or NaN", () => {
    expect(deltaText({ ...base, deltaPercent: null })).toBe("+5.0 ms (n/a)");
    expect(deltaText({ ...base, delta: null, deltaPercent: null })).toBe("n/a");
    expect(deltaText({ ...base, delta: Number.NaN, deltaPercent: Number.POSITIVE_INFINITY })).toBe("n/a");
    expect(deltaText({ ...base, deltaPercent: Number.POSITIVE_INFINITY })).toBe("+5.0 ms (n/a)");
  });
  it("shows zero without a sign", () => {
    expect(deltaText({ ...base, delta: 0, deltaPercent: 0 })).toBe("0.0 ms (0.0%)");
  });
});

describe("validateBenchmarkRequest", () => {
  const ok: BenchmarkRequest = { ...DEFAULT_GENERATE_REQUEST, prompt: "hi", warmupRuns: 1, measuredRuns: 3, label: null };
  it("accepts valid requests and the server label regex", () => {
    expect(validateBenchmarkRequest(ok)).toEqual([]);
    expect(validateBenchmarkRequest({ ...ok, label: "run A_1.2-x" })).toEqual([]);
  });
  it("rejects out-of-range counts and bad labels", () => {
    expect(validateBenchmarkRequest({ ...ok, warmupRuns: 6 })[0]).toContain("warm-up");
    expect(validateBenchmarkRequest({ ...ok, warmupRuns: -1 })).toHaveLength(1);
    expect(validateBenchmarkRequest({ ...ok, measuredRuns: 0 })[0]).toContain("measured");
    expect(validateBenchmarkRequest({ ...ok, measuredRuns: 201 })).toHaveLength(1);
    expect(validateBenchmarkRequest({ ...ok, measuredRuns: 2.5 })).toHaveLength(1);
    expect(validateBenchmarkRequest({ ...ok, label: "=cmd" })[0]).toContain("Label");
    expect(validateBenchmarkRequest({ ...ok, label: "x".repeat(65) })).toHaveLength(1);
  });
  it("includes the shared generation validation", () => {
    expect(validateBenchmarkRequest({ ...ok, topK: 5 })).toContain("top_k/top_p require temperature > 0 (temperature 0 is greedy)");
  });
});

describe("formatPercentiles", () => {
  const sum = (values: number[]) => {
    const n = values.length;
    return { n, min: 1, mean: 1, median: 1, max: 1, percentiles: percentileResults(values), outliers: null };
  };
  const seq = (n: number) => Array.from({ length: n }, (_, i) => 60 + i * 0.1);
  it("shows insufficient samples with the needed count, never a number", () => {
    expect(formatPercentiles(sum([1, 2, 3]), "ms")).toBe(
      "p50 n/a (insufficient samples: 3 of 5 needed) · p95 n/a (insufficient samples: 3 of 20 needed) · p99 n/a (insufficient samples: 3 of 100 needed) ms",
    );
  });
  it("shows p50 and p95 at 25 samples and all three at 120", () => {
    expect(formatPercentiles(sum(seq(25)), "ms")).toMatch(/^p50 6\d\.\d · p95 6\d\.\d · p99 n\/a \(insufficient samples: 25 of 100 needed\) ms$/);
    expect(formatPercentiles(sum(seq(120)), "ms")).toMatch(/^p50 \d+\.\d · p95 \d+\.\d · p99 \d+\.\d ms$/);
  });
  it("renders a missing percentile without a reason as n/a", () => {
    const s = sum([1, 2, 3, 4, 5]);
    s.percentiles.p50 = { value: null, n: 5, requiredN: 5, reason: null };
    expect(formatPercentiles(s, "ms")).toContain("p50 n/a ·");
  });
});
