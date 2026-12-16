/**
 * DEMO FIXTURES. Every value in this file is INVENTED for illustration. None of it was
 * produced by a model, a benchmark or any hardware. It exists so the UI can be shown and
 * tested without a backend, and it is always displayed with a demo label.
 */
import type { Metric } from "../../domain/provenance";
import { PERCENTILE_METHOD, outlierCount, percentileResults } from "../../domain/statistics";
import type { BenchmarkMetricKey, BenchmarkObservation, BenchmarkRecord, MetricSummary, ResourceSummary } from "../../domain/benchmark";
import type { EvaluationItem, EvaluationRecord, EvaluatorInfo, SampleDataset } from "../../domain/evaluation";
import type { Experiment, ExperimentResults } from "../../domain/experiment";
import type { FailureEvent, HistogramSeries, MetricSeries, ObservabilitySummary, Quantile } from "../../domain/observability";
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

/** Invented model architecture for the demo KV figure: 2 x layers(24) x kv_heads(4) x head_dim(64) x 4 bytes. */
export const DEMO_KV_BYTES_PER_TOKEN = 2 * 24 * 4 * 64 * 4;

const SWEEP_TARGETS = [16, 64, 128, 256, 512];

/** Deterministic observations for one sweep point: latency grows with the prompt length. */
function sweepObservations(target: number, early: number): BenchmarkObservation[] {
  let seed = 777 + target;
  const next = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed / 2147483648;
  };
  return Array.from({ length: 20 }, (_, i) => obs(i, 55 + target * 0.9 + next() * 6, 24 + next() * 2, i < early ? 9 : 16));
}

const SWEEP_EXPERIMENT: Experiment = {
  experimentId: "demo-exp-sweep",
  name: "demo-context-sweep",
  question: "How does time to first token grow with prompt length? (invented demo data)",
  kind: "context_sweep",
  createdAt: new Date(T0 + 30 * 3_600_000),
  warmupRuns: 1,
  measuredRuns: 20,
  config: { max_new_tokens: 16, temperature: 0 },
  promptSha256: null,
  promptChars: null,
  sweepTargets: SWEEP_TARGETS,
  sweepFillerVersion: "sweep-filler-1",
  source: "demo",
};

const REPEAT_EXPERIMENT: Experiment = {
  experimentId: "demo-exp-repeat",
  name: "demo-repeat",
  question: "Is latency stable when one prompt is repeated 100 times? (invented demo data)",
  kind: "repeat",
  createdAt: new Date(T0 + 29 * 3_600_000),
  warmupRuns: 1,
  measuredRuns: 100,
  config: { max_new_tokens: 16, temperature: 0 },
  promptSha256: DEMO_PROMPT_HASH,
  promptChars: 24,
  sweepTargets: null,
  sweepFillerVersion: null,
  source: "demo",
};

const demoRun = (experimentId: string, runId: string, planned: number, hours: number) => ({
  runId,
  experimentId,
  createdAt: new Date(T0 + hours * 3_600_000),
  finishedAt: new Date(T0 + hours * 3_600_000 + 90_000),
  status: "completed" as const,
  errorCode: null,
  pointsPlanned: planned,
  pointsDone: planned,
});

const SWEEP_RUN = demoRun("demo-exp-sweep", "demo-run-sweep", SWEEP_TARGETS.length, 31);
const REPEAT_RUN = demoRun("demo-exp-repeat", "demo-run-repeat", 1, 30);

const EARLY_STOPS = 3;

const SWEEP_RESULTS: ExperimentResults = {
  experiment: SWEEP_EXPERIMENT,
  run: SWEEP_RUN,
  points: SWEEP_TARGETS.map((target, i) => {
    const early = target === 256 ? EARLY_STOPS : 0;
    return {
      pointIndex: i,
      label: `${target} tokens`,
      targetPromptTokens: target,
      earlyStopRuns: early,
      kvCacheEstimateBytes: DEMO_KV_BYTES_PER_TOKEN * target,
      benchmark: bench(`demo-sweep-point-${i}`, 31, sweepObservations(target, early), {
        label: `${target} tokens`,
        promptTokens: target,
        measuredRuns: 20,
      }),
    };
  }),
  warnings: [`DEMO DATA: ${EARLY_STOPS} of 20 runs at the 256 tokens point stopped before max_new_tokens (invented example of a warning).`],
  percentileMethod: PERCENTILE_METHOD,
};

const REPEAT_RESULTS: ExperimentResults = {
  experiment: REPEAT_EXPERIMENT,
  run: REPEAT_RUN,
  points: [
    {
      pointIndex: 0,
      label: "repeat",
      targetPromptTokens: null,
      earlyStopRuns: 0,
      kvCacheEstimateBytes: null,
      benchmark: bench("demo-repeat-point-0", 30, syntheticObservations(100), { label: "repeat", measuredRuns: 100 }),
    },
  ],
  warnings: [],
  percentileMethod: PERCENTILE_METHOD,
};

export const DEMO_EXPERIMENTS: Experiment[] = [REPEAT_EXPERIMENT, SWEEP_EXPERIMENT];
export const DEMO_EXPERIMENT_RESULTS: ExperimentResults[] = [REPEAT_RESULTS, SWEEP_RESULTS];


/** Invented evaluation history. The scores and latencies are made up for illustration. */
const DEMO_DATASET = { name: "sample-arithmetic-v1", source: "bundled synthetic sample", licence: "project-authored; same licence as this repository", sha256: "d".repeat(64), itemCount: 20 };
const DEMO_EVAL_PERCENTILES = (n: number) => ({
  p50: { value: 60, n, requiredN: 5, reason: null },
  p95: { value: n >= 20 ? 70 : null, n, requiredN: 20, reason: n >= 20 ? null : ("insufficient_samples" as const) },
  p99: { value: null, n, requiredN: 100, reason: "insufficient_samples" as const },
});

function demoEvaluation(id: string, label: string, createdAt: string, passing: number, ttft: number): EvaluationRecord {
  const items: EvaluationItem[] = Array.from({ length: 20 }, (_, index) => ({
    index,
    status: "scored",
    score: index < passing ? 1 : 0,
    failureCode: null,
    promptTokens: 12,
    outputTokens: 3,
    ttftMs: ttft,
    totalMs: ttft + 20,
    outputSha256: null,
  }));
  return {
    evaluationId: id,
    createdAt: new Date(createdAt),
    label,
    status: "completed",
    errorCode: null,
    modelId: "demo/sample-model",
    revision: "demo",
    evaluatorName: "contains",
    evaluatorVersion: "1",
    dataset: DEMO_DATASET,
    config: { max_new_tokens: 8, temperature: 0 },
    items,
    summary: {
      nItems: 20,
      nScored: 20,
      nFailed: 0,
      nNotRun: 0,
      scoreMean: passing / 20,
      passRate: passing / 20,
      ttftMs: DEMO_EVAL_PERCENTILES(20),
      totalMs: DEMO_EVAL_PERCENTILES(20),
      ttftMsMean: ttft,
      totalMsMean: ttft + 20,
      complete: true,
    },
    environment: { source: "demo", engine: "demo" },
    limitations: ["Synthetic demo data for illustration; not measurements."],
    protocolVersion: "inferx-eval-1",
  };
}

export const DEMO_EVALUATIONS: EvaluationRecord[] = [demoEvaluation("demo-eval-1", "demo-baseline", "2026-12-14T09:00:00Z", 17, 60), demoEvaluation("demo-eval-2", "demo-smaller", "2026-12-14T09:30:00Z", 15, 40)];

export const DEMO_EVALUATORS: EvaluatorInfo[] = [
  { name: "exact_match", version: "1", limitations: "Demo text: 1.0 only if the normalised output equals the reference." },
  { name: "contains", version: "1", limitations: "Demo text: 1.0 if the normalised reference appears inside the normalised output." },
  { name: "token_f1", version: "1", limitations: "Demo text: word-level F1 between output and reference." },
];

export const DEMO_SAMPLES: SampleDataset[] = [{ id: "sample-arithmetic-v1", name: "sample-arithmetic-v1", itemCount: 20, sha256: "d".repeat(64), source: "bundled synthetic sample", licence: "project-authored; same licence as this repository" }];

// ---- observability: invented numbers for the demo mode; the page labels them as such ----

const dq = (value: number | null, n: number, requiredN: number): Quantile => ({
  value,
  n,
  requiredN,
  reason: value === null ? "insufficient_samples" : null,
});
const dseries = (name: string, labels: Record<string, string>, value: number): MetricSeries => ({ name, labels, value });
const dhist = (name: string, labels: Record<string, string>, count: number, p50: number, p95: number | null, p99: number | null): HistogramSeries => ({
  name,
  labels,
  count,
  sum: count * p50,
  buckets: [
    { le: p50, count: Math.ceil(count * 0.6) },
    { le: p50 * 2, count },
  ],
  p50: dq(p50, count, 5),
  p95: dq(p95, count, 20),
  p99: dq(p99, count, 100),
  method: "histogram_bucket_upper_bound",
});

export const DEMO_OBSERVABILITY: ObservabilitySummary = {
  startedAt: new Date(Date.UTC(2026, 10, 1, 9, 0, 0)),
  uptimeS: 5400,
  counters: [
    dseries("http_requests_total", { route: "/health", method: "GET", status_class: "2xx" }, 120),
    dseries("http_requests_total", { route: "/v1/generate", method: "POST", status_class: "2xx" }, 38),
    dseries("http_requests_total", { route: "/v1/generate", method: "POST", status_class: "4xx" }, 3),
    dseries("http_requests_total", { route: "/v1/generate/stream", method: "POST", status_class: "2xx" }, 21),
    dseries("http_requests_total", { route: "/v1/generate", method: "POST", status_class: "5xx" }, 1),
    dseries("http_requests_total", { route: "unmatched", method: "GET", status_class: "4xx" }, 2),
    dseries("inference_total", { kind: "generate", outcome: "completed", error_code: "none" }, 37),
    dseries("inference_total", { kind: "generate", outcome: "failed", error_code: "inference_failed" }, 1),
    dseries("inference_total", { kind: "stream", outcome: "completed", error_code: "none" }, 19),
    dseries("inference_total", { kind: "stream", outcome: "cancelled", error_code: "none" }, 2),
    dseries("requests_rejected_total", { reason: "full" }, 2),
    dseries("jobs_total", { kind: "benchmark", status: "completed" }, 4),
  ],
  gauges: [dseries("queue_running", {}, 0), dseries("queue_waiting", {}, 0)],
  histograms: [
    dhist("http_request_duration_ms", { route: "/v1/generate" }, 42, 200, 500, null),
    dhist("ttft_ms", { kind: "generate" }, 37, 100, 200, null),
    dhist("ttft_ms", { kind: "stream" }, 19, 100, null, null),
    dhist("total_ms", { kind: "generate" }, 37, 500, 1000, null),
    dhist("queue_wait_ms", {}, 3, 20, null, null),
  ],
  internalErrors: 0,
  source: "demo",
};

export const DEMO_FAILURE_EVENTS: FailureEvent[] = [
  { time: new Date(Date.UTC(2026, 10, 1, 10, 25, 0)), requestId: "demo-req-4", route: "/v1/generate", method: "POST", status: 500, errorCode: "inference_failed", durationMs: 312.4 },
  { time: new Date(Date.UTC(2026, 10, 1, 10, 12, 0)), requestId: "demo-req-3", route: "unmatched", method: "GET", status: 404, errorCode: "not_found", durationMs: 0.6 },
  { time: new Date(Date.UTC(2026, 10, 1, 9, 50, 0)), requestId: "demo-req-2", route: "/v1/generate", method: "POST", status: 422, errorCode: "invalid_request", durationMs: 1.2 },
  { time: new Date(Date.UTC(2026, 10, 1, 9, 31, 0)), requestId: "demo-req-1", route: "/v1/generate", method: "POST", status: 429, errorCode: "overloaded", durationMs: 0.9 },
];
