/**
 * DEMO FIXTURES. Every value in this file is INVENTED for illustration. None of it was
 * produced by a model, a benchmark or any hardware. It exists so the UI can be shown and
 * tested without a backend, and it is always displayed with a demo label.
 */
import type { Metric } from "../../domain/provenance";
import { PERCENTILE_METHOD, outlierCount, percentileResults } from "../../domain/statistics";
import type { BenchmarkMetricKey, BenchmarkObservation, BenchmarkRecord, MetricSummary, ResourceSummary } from "../../domain/benchmark";
import type { SystemResources } from "../../domain/resources";
import type { RunSummary } from "../../domain/run";

/** Invented machine readings, shown only with a demo badge. */
export const DEMO_RESOURCES: ResourceSummary = {
  intervalMs: 200,
  samples: 12,
  processCpuPercentMean: 310,
  processCpuPercentMax: 395,
  processRssMbStart: 1480,
  processRssMbMax: 1512,
  processRssMbEnd: 1505,
  systemCpuPercentMean: 41,
  systemRamTotalMb: 16384,
  systemRamAvailableMbMin: 7200,
  cpuCount: 8,
  gpu: "not captured",
  error: null,
};

export const DEMO_SYSTEM_RESOURCES: SystemResources = {
  takenAt: new Date(Date.UTC(2026, 10, 1, 9, 0, 0)),
  processCpuPercent: 8,
  processRssMb: 1505,
  processThreads: 12,
  cpuCount: 8,
  systemCpuPercent: 14,
  ramTotalMb: 16384,
  ramAvailableMb: 7400,
  gpu: "not captured",
  note: "Synthetic demo snapshot; not a measurement.",
  source: "demo",
};

export const DEMO_DATA_NOTICE = "Synthetic sample data for illustration; not measurements.";

const demo = (value: number | null): Metric => ({ value, provenance: "demo" });
/** Not a real hash: demo records carry a placeholder identity. */
const DEMO_PROMPT_HASH = "de".repeat(32);
const T0 = Date.UTC(2026, 10, 1, 9, 0, 0);

function run(i: number, overrides: Partial<RunSummary> = {}): RunSummary {
  const tokens = 16 + (i % 4) * 8;
  return {
    requestId: `demo-run-${String(i).padStart(2, "0")}`,
    createdAt: new Date(T0 + i * 3_600_000),
    kind: i % 2 === 0 ? "generate" : "stream",
    status: "completed",
    finishReason: "length",
    promptTokens: 8 + (i % 3),
    outputTokens: tokens,
    ttft: demo(60 + (i % 5) * 4),
    tpot: demo(24 + (i % 3)),
    decodeTps: demo(36 + (i % 4)),
    total: demo(400 + tokens * 25),
    environment: { device: "demo", note: "synthetic" },
    source: "demo",
    ...overrides,
  };
}

const none = demo(null);

/** Oldest to newest by construction; the adapter sorts newest first. */
export const DEMO_RUNS: RunSummary[] = [
  run(0),
  run(1),
  run(2),
  run(3, { outputTokens: 1, finishReason: "stop", tpot: none, decodeTps: none, total: demo(95) }),
  run(4),
  run(5, { status: "failed", finishReason: null, outputTokens: null, promptTokens: 9, ttft: none, tpot: none, decodeTps: none, total: none }),
  run(6),
  run(7),
  run(8, { status: "cancelled", finishReason: "cancelled", outputTokens: 5 }),
  run(9),
  run(10),
  run(11),
];

/** Synthetic per-token offsets (ns after request start) consistent with a demo run's metrics. */
export function demoOffsetsNs(r: RunSummary): number[] {
  const n = r.outputTokens ?? 0;
  if (n < 1 || r.ttft.value === null) return [];
  const first = r.ttft.value * 1e6;
  const step = (r.tpot.value ?? 0) * 1e6;
  return Array.from({ length: n }, (_, i) => Math.round(first + i * step));
}

function summarize(values: (number | null)[]): MetricSummary {
  const v = values.filter((x): x is number => x !== null).sort((a, b) => a - b);
  const percentiles = percentileResults(values);
  if (v.length === 0) return { n: 0, min: null, mean: null, median: null, max: null, percentiles, outliers: null };
  const mid = Math.floor(v.length / 2);
  const median = v.length % 2 ? v[mid]! : (v[mid - 1]! + v[mid]!) / 2;
  return { n: v.length, min: v[0]!, mean: v.reduce((a, b) => a + b, 0) / v.length, median, max: v[v.length - 1]!, percentiles, outliers: outlierCount(values) };
}

function obs(index: number, ttft: number, tpot: number, tokens = 16): BenchmarkObservation {
  const first = ttft * 1e6;
  return {
    index,
    outputTokens: tokens,
    ttftMs: ttft,
    tpotMs: tpot,
    decodeTps: Math.round((1000 / tpot) * 10) / 10,
    totalMs: ttft + tpot * (tokens - 1),
    tokenOffsetsNs: Array.from({ length: tokens }, (_, i) => Math.round(first + i * tpot * 1e6)),
  };
}

function bench(id: string, hoursAfter: number, observations: BenchmarkObservation[], over: Partial<BenchmarkRecord> = {}): BenchmarkRecord {
  const keys: [BenchmarkMetricKey, (o: BenchmarkObservation) => number | null][] = [
    ["ttft_ms", (o) => o.ttftMs],
    ["tpot_ms", (o) => o.tpotMs],
    ["decode_tps", (o) => o.decodeTps],
    ["total_ms", (o) => o.totalMs],
  ];
  return {
    benchmarkId: id,
    createdAt: new Date(T0 + hoursAfter * 3_600_000),
    label: null,
    status: "completed",
    errorCode: null,
    modelId: "demo/sample-model",
    revision: "demo",
    promptTokens: 9,
    config: { max_new_tokens: 16, temperature: 0 },
    warmupRuns: 1,
    measuredRuns: observations.length,
    observations,
    summaries: Object.fromEntries(keys.map(([k, f]) => [k, summarize(observations.map(f))])) as Record<BenchmarkMetricKey, MetricSummary>,
    environment: { device: "demo", note: "synthetic" },
    limitations: ["DEMO DATA: invented for illustration; not measurements.", "Benchmark protocol inferx-bench-1: see docs/benchmark-protocol.md."],
    source: "demo",
    protocolVersion: "inferx-bench-1",
    promptSha256: DEMO_PROMPT_HASH,
    promptChars: 24,
    percentileMethod: PERCENTILE_METHOD,
    resources: DEMO_RESOURCES,
    ...over,
  };
}

/** Deterministic pseudo-random observations (a small linear congruential generator) so the demo
 * can show a p99. Invented values, labelled demo everywhere they are displayed. */
function syntheticObservations(count: number): BenchmarkObservation[] {
  let seed = 12345;
  const next = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed / 2147483648;
  };
  return Array.from({ length: count }, (_, i) => {
    const spike = i % 37 === 36 ? 25 : 0; // a few slow runs, so outliers exist
    return obs(i, 60 + next() * 8 + spike, 24 + next() * 3);
  });
}

export const DEMO_BENCHMARKS: BenchmarkRecord[] = [
  bench("demo-bench-1", 20, [obs(0, 61, 24), obs(1, 64, 25), obs(2, 62, 24)], { label: "demo baseline" }),
  bench("demo-bench-2", 21, [obs(0, 66, 27), obs(1, 69, 28), obs(2, 67, 27)], { label: "demo candidate" }),
  bench("demo-bench-3", 22, [obs(0, 63, 25)], {
    label: "demo failed",
    status: "failed",
    errorCode: "inference_failed",
    measuredRuns: 3,
    config: { max_new_tokens: 32, temperature: 0 },
    protocolVersion: null,
    promptSha256: null,
    promptChars: null,
    percentileMethod: PERCENTILE_METHOD,
    resources: null,
    limitations: ["DEMO DATA: invented for illustration; not measurements.", "Basic benchmark: not a benchmark protocol."],
  }),
  bench("demo-bench-4", 23, syntheticObservations(120), { label: "demo 120 runs" }),
];

export const DEMO_STREAM_TEXT = "Synthetic sample text for illustration.";
