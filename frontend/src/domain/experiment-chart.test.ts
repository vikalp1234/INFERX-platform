import { describe, expect, it } from "vitest";
import type { BenchmarkMetricKey, BenchmarkObservation, BenchmarkRecord, MetricSummary } from "./benchmark";
import { contextSeries, stripSeries } from "./experiment-chart";
import type { ExperimentPoint } from "./experiment";
import { percentileResults } from "./statistics";

const obs = (i: number, ttft: number | null, total: number): BenchmarkObservation => ({ index: i, outputTokens: 8, ttftMs: ttft, tpotMs: ttft === null ? null : 20, decodeTps: null, totalMs: total, tokenOffsetsNs: [] });
const summary = (values: (number | null)[], median: number | null): MetricSummary => ({ n: values.filter((v) => v !== null).length, min: null, mean: null, median, max: null, percentiles: percentileResults(values), outliers: null });

function point(index: number, promptTokens: number, ttfts: (number | null)[]): ExperimentPoint {
  const observations = ttfts.map((t, i) => obs(i, t, 100 + i));
  const record = {
    benchmarkId: `b${index}`,
    promptTokens,
    observations,
    summaries: {
      ttft_ms: summary(ttfts, ttfts.length ? 50 + index : null),
      tpot_ms: summary(observations.map((o) => o.tpotMs), null),
      decode_tps: summary([], null),
      total_ms: summary(observations.map((o) => o.totalMs), 120 + index),
    } as Record<BenchmarkMetricKey, MetricSummary>,
  } as unknown as BenchmarkRecord;
  return { pointIndex: index, label: `${promptTokens} tokens`, targetPromptTokens: promptTokens, earlyStopRuns: 0, kvCacheEstimateBytes: null, benchmark: record };
}

describe("stripSeries", () => {
  it("lists raw values per point and draws a marker only where the percentile exists", () => {
    const many = Array.from({ length: 25 }, (_, i) => 40 + i);
    const series = stripSeries([point(0, 16, many), point(1, 64, [10, 11, 12])], "ttft_ms");
    expect(series[0]?.values).toHaveLength(25);
    expect(series[0]?.p50).not.toBeNull();
    expect(series[0]?.p95).not.toBeNull();
    expect(series[1]?.values).toEqual([10, 11, 12]);
    expect(series[1]?.p50).toBeNull();
    expect(series[1]?.p95).toBeNull();
  });
  it("skips null observations and handles a point with no observations", () => {
    const series = stripSeries([point(0, 16, [null, 5, null]), point(1, 64, [])], "ttft_ms");
    expect(series[0]?.values).toEqual([5]);
    expect(series[1]?.values).toEqual([]);
  });
  it("switches metric", () => {
    expect(stripSeries([point(0, 16, [1, 2])], "total_ms")[0]?.values).toEqual([100, 101]);
    expect(stripSeries([point(0, 16, [1, 2])], "tpot_ms")[0]?.values).toEqual([20, 20]);
  });
});

describe("contextSeries", () => {
  it("orders by observed prompt tokens and carries medians, null when absent", () => {
    const rows = contextSeries([point(1, 64, [1]), point(0, 16, []), point(2, 32, [1])]);
    expect(rows.map((r) => r.observedTokens)).toEqual([16, 32, 64]);
    expect(rows[0]).toMatchObject({ medianTtftMs: null, medianTotalMs: 120 });
    expect(rows[2]).toMatchObject({ medianTtftMs: 51, medianTotalMs: 121 });
  });
});
