import { ApiError } from "../../domain/api-error";
import { CAPABILITY_NAMES, type CapabilityName, type EngineInfo } from "../../domain/engine";
import { type ModelStatus, toModelState } from "../../domain/model";
import type { Metric } from "../../domain/provenance";
import {
  BENCHMARK_METRICS,
  type BenchmarkComparison,
  type BenchmarkJob,
  type BenchmarkMetricKey,
  type BenchmarkObservation,
  type BenchmarkPage,
  type BenchmarkRecord,
  type MetricSummary,
  type PercentileResult,
  type ResourceSummary,
} from "../../domain/benchmark";
import type {
  DatasetProvenance,
  EvaluationComparison,
  EvaluationItem,
  EvaluationJob,
  EvaluationPage,
  EvaluationRecord,
  EvaluationSummary,
  EvaluatorInfo,
  SampleDataset,
} from "../../domain/evaluation";
import type { Experiment, ExperimentPage, ExperimentPoint, ExperimentResults, ExperimentRun } from "../../domain/experiment";
import type { FailureEvent, FailureEventPage, HistogramSeries, Labels, MetricSeries, ObservabilitySummary, Quantile } from "../../domain/observability";
import type { SystemResources } from "../../domain/resources";
import type { GenerationMetrics } from "../../domain/generation";
import type { RunDetail, RunKind, RunPage, RunStatus, RunSummary } from "../../domain/run";
import type { TokenizeResult } from "../../domain/tokenize";
import type { Agreement, MatrixResult, MatrixStatus, MatrixVariant, VariantStatus } from "../../domain/matrix";
import type { Baseline, CostResult, MetricJudgement, RegressionResult, RegressionVerdict } from "../../domain/regression";
import type { Json } from "./dto";

const bad = (what: string) => new ApiError("unexpected_response", `unexpected ${what} from the API`, 200);

function asRecord(value: unknown, what: string): Json {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw bad(what);
  return value as Json;
}

const str = (v: unknown, what: string): string => {
  if (typeof v !== "string") throw bad(what);
  return v;
};

const numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strOrNull = (v: unknown): string | null => (typeof v === "string" ? v : null);
const measured = (v: unknown): Metric => ({ value: numOrNull(v), provenance: "measured" });

export function toModelStatus(data: unknown): ModelStatus {
  const d = asRecord(data, "model status");
  if (typeof d["loaded"] !== "boolean") throw bad("model status");
  return {
    loaded: d["loaded"],
    state: toModelState(d["state"]),
    modelId: str(d["model_id"], "model status"),
    revision: str(d["revision"], "model status"),
    controlEnabled: d["control_enabled"] === true,
    engine: toEngine(d["engine"]),
  };
}

function toEngine(value: unknown): EngineInfo | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const e = value as Json;
  if (typeof e["name"] !== "string" || typeof e["version"] !== "string") return null;
  const raw = typeof e["capabilities"] === "object" && e["capabilities"] !== null ? (e["capabilities"] as Json) : {};
  const capabilities = Object.fromEntries(CAPABILITY_NAMES.map((n) => [n, raw[n] === true])) as Record<CapabilityName, boolean>;
  const precisions = Array.isArray(e["precisions"]) ? e["precisions"].filter((p): p is string => typeof p === "string") : [];
  return { name: e["name"], version: e["version"], capabilities, precisions };
}

const KINDS: readonly RunKind[] = ["generate", "stream"];
const STATUSES: readonly RunStatus[] = ["completed", "failed", "cancelled"];

export function toRun(data: unknown): RunSummary {
  const d = asRecord(data, "run");
  const createdAt = new Date(str(d["created_at"], "run"));
  const env = typeof d["environment"] === "object" && d["environment"] !== null ? (d["environment"] as Json) : {};
  return {
    requestId: str(d["request_id"], "run"),
    createdAt,
    kind: KINDS.find((k) => k === d["kind"]) ?? "unknown",
    status: STATUSES.find((s) => s === d["status"]) ?? "unknown",
    finishReason: strOrNull(d["finish_reason"]),
    promptTokens: numOrNull(d["prompt_tokens"]),
    outputTokens: numOrNull(d["output_tokens"]),
    ttft: measured(d["ttft_ms"]),
    tpot: measured(d["tpot_ms"]),
    decodeTps: measured(d["decode_tps"]),
    total: measured(d["total_ms"]),
    environment: Object.fromEntries(Object.entries(env).map(([k, v]) => [k, String(v)])),
    source: "live",
  };
}

export function toRunPage(data: unknown): RunPage {
  const d = asRecord(data, "run list");
  if (!Array.isArray(d["items"]) || typeof d["total"] !== "number") throw bad("run list");
  return { items: d["items"].map(toRun), total: d["total"] };
}

const numArray = (v: unknown): number[] => (Array.isArray(v) ? v.filter((x): x is number => typeof x === "number") : []);
const rec = (v: unknown): Json => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Json) : {});

export function toRunDetail(data: unknown): RunDetail {
  const d = asRecord(data, "run");
  return { ...toRun(d), tokenOffsetsNs: numArray(d["token_offsets_ns"]), config: { ...rec(d["config"]) } };
}

export function toTokenizeResult(data: unknown): TokenizeResult {
  const d = asRecord(data, "tokenize result");
  if (typeof d["token_count"] !== "number" || !Array.isArray(d["tokens"])) throw bad("tokenize result");
  const tokens = d["tokens"].map((t) => {
    const r = asRecord(t, "token");
    if (typeof r["id"] !== "number") throw bad("token");
    return { id: r["id"], text: str(r["text"], "token") };
  });
  return { tokenCount: d["token_count"], tokens };
}

function labelled(v: unknown): Metric {
  const d = rec(v);
  const provenance = d["provenance"] === "derived_from_model_config" ? "derived" : "measured";
  return { value: numOrNull(d["value"]), provenance };
}

export function toGenerationMetrics(v: unknown): GenerationMetrics {
  const d = rec(v);
  return {
    ttft: labelled(d["ttft_ms"]),
    tpot: labelled(d["tpot_ms"]),
    decodeTps: labelled(d["decode_tps"]),
    total: labelled(d["total_ms"]),
    kvCacheBytes: d["kv_cache_bytes_estimate"] === undefined ? null : labelled(d["kv_cache_bytes_estimate"]),
  };
}

function toObservation(data: unknown): BenchmarkObservation {
  const d = asRecord(data, "observation");
  return {
    index: typeof d["index"] === "number" ? d["index"] : 0,
    outputTokens: typeof d["output_tokens"] === "number" ? d["output_tokens"] : 0,
    ttftMs: numOrNull(d["ttft_ms"]),
    tpotMs: numOrNull(d["tpot_ms"]),
    decodeTps: numOrNull(d["decode_tps"]),
    totalMs: typeof d["total_ms"] === "number" ? d["total_ms"] : 0,
    tokenOffsetsNs: numArray(d["token_offsets_ns"]),
  };
}

const PERCENTILES = [
  ["p50", 5],
  ["p95", 20],
  ["p99", 100],
] as const;

function toPercentile(v: unknown, n: number, requiredN: number): PercentileResult {
  const d = rec(v);
  const value = numOrNull(d["value"]);
  if (typeof d["n"] !== "number") return { value: null, n, requiredN, reason: "insufficient_samples" };
  return {
    value,
    n: d["n"],
    requiredN: typeof d["required_n"] === "number" ? d["required_n"] : requiredN,
    reason: d["reason"] === "insufficient_samples" ? "insufficient_samples" : null,
  };
}

function toSummary(v: unknown): MetricSummary {
  const d = rec(v);
  const n = typeof d["n"] === "number" ? d["n"] : 0;
  const raw = rec(d["percentiles"]);
  const [p50, p95, p99] = PERCENTILES.map(([key, need]) => toPercentile(raw[key], n, need));
  return {
    n,
    min: numOrNull(d["min"]),
    mean: numOrNull(d["mean"]),
    median: numOrNull(d["median"]),
    max: numOrNull(d["max"]),
    percentiles: { p50: p50 as PercentileResult, p95: p95 as PercentileResult, p99: p99 as PercentileResult },
    outliers: typeof d["outliers"] === "number" ? d["outliers"] : null,
  };
}

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** Tolerant on purpose: absent, null or malformed resources mean "not captured". */
function toResources(v: unknown): ResourceSummary | null {
  if (typeof v !== "object" || v === null || Array.isArray(v)) return null;
  const d = v as Json;
  const need = ["interval_ms", "samples", "process_rss_mb_start", "process_rss_mb_max", "process_rss_mb_end", "system_ram_total_mb", "system_ram_available_mb_min", "cpu_count"];
  if (!need.every((k) => finite(d[k]))) return null;
  return {
    intervalMs: d["interval_ms"] as number,
    samples: d["samples"] as number,
    processCpuPercentMean: numOrNull(d["process_cpu_percent_mean"]),
    processCpuPercentMax: numOrNull(d["process_cpu_percent_max"]),
    processRssMbStart: d["process_rss_mb_start"] as number,
    processRssMbMax: d["process_rss_mb_max"] as number,
    processRssMbEnd: d["process_rss_mb_end"] as number,
    systemCpuPercentMean: numOrNull(d["system_cpu_percent_mean"]),
    systemRamTotalMb: d["system_ram_total_mb"] as number,
    systemRamAvailableMbMin: d["system_ram_available_mb_min"] as number,
    cpuCount: d["cpu_count"] as number,
    gpu: "not captured",
    error: strOrNull(d["error"]),
  };
}

export function toSystemResources(data: unknown): SystemResources {
  const d = asRecord(data, "system resources");
  const process = asRecord(d["process"], "system resources");
  const system = asRecord(d["system"], "system resources");
  const num = (v: unknown): number => {
    if (!finite(v)) throw bad("system resources");
    return v;
  };
  return {
    takenAt: new Date(str(d["taken_at"], "system resources")),
    processCpuPercent: num(process["cpu_percent"]),
    processRssMb: num(process["rss_mb"]),
    processThreads: num(process["threads"]),
    cpuCount: num(system["cpu_count"]),
    systemCpuPercent: num(system["cpu_percent"]),
    ramTotalMb: num(system["ram_total_mb"]),
    ramAvailableMb: num(system["ram_available_mb"]),
    gpu: "not captured",
    note: typeof d["note"] === "string" ? d["note"] : "",
    source: "live",
  };
}

export function toBenchmark(data: unknown): BenchmarkRecord {
  const d = asRecord(data, "benchmark");
  const summaries = rec(d["summaries"]);
  const bySummary = Object.fromEntries(BENCHMARK_METRICS.map((k) => [k, toSummary(summaries[k])])) as Record<BenchmarkMetricKey, MetricSummary>;
  const status = d["status"] === "completed" || d["status"] === "failed" || d["status"] === "cancelled" ? d["status"] : "unknown";
  return {
    benchmarkId: str(d["benchmark_id"], "benchmark"),
    createdAt: new Date(str(d["created_at"], "benchmark")),
    label: strOrNull(d["label"]),
    status,
    errorCode: strOrNull(d["error_code"]),
    modelId: str(d["model_id"], "benchmark"),
    revision: str(d["revision"], "benchmark"),
    promptTokens: typeof d["prompt_tokens"] === "number" ? d["prompt_tokens"] : 0,
    config: { ...rec(d["config"]) },
    warmupRuns: typeof d["warmup_runs"] === "number" ? d["warmup_runs"] : 0,
    measuredRuns: typeof d["measured_runs"] === "number" ? d["measured_runs"] : 0,
    observations: Array.isArray(d["observations"]) ? d["observations"].map(toObservation) : [],
    summaries: bySummary,
    environment: Object.fromEntries(Object.entries(rec(d["environment"])).map(([k, v]) => [k, String(v)])),
    limitations: Array.isArray(d["limitations"]) ? d["limitations"].filter((x): x is string => typeof x === "string") : [],
    source: "live",
    protocolVersion: strOrNull(d["protocol_version"]),
    promptSha256: strOrNull(d["prompt_sha256"]),
    promptChars: typeof d["prompt_chars"] === "number" ? d["prompt_chars"] : null,
    percentileMethod: typeof d["percentile_method"] === "string" ? d["percentile_method"] : "",
    resources: toResources(d["resources"]),
  };
}

export function toBenchmarkPage(data: unknown): BenchmarkPage {
  const d = asRecord(data, "benchmark list");
  if (!Array.isArray(d["items"]) || typeof d["total"] !== "number") throw bad("benchmark list");
  return { items: d["items"].map(toBenchmark), total: d["total"] };
}

export function toComparison(data: unknown): BenchmarkComparison {
  const d = asRecord(data, "comparison");
  if (!Array.isArray(d["metrics"])) throw bad("comparison");
  return {
    a: str(d["a"], "comparison"),
    b: str(d["b"], "comparison"),
    metrics: d["metrics"].map((m) => {
      const r = asRecord(m, "comparison metric");
      return {
        metric: str(r["metric"], "comparison metric") as BenchmarkMetricKey,
        nA: typeof r["n_a"] === "number" ? r["n_a"] : 0,
        nB: typeof r["n_b"] === "number" ? r["n_b"] : 0,
        meanA: numOrNull(r["mean_a"]),
        meanB: numOrNull(r["mean_b"]),
        delta: numOrNull(r["delta"]),
        deltaPercent: numOrNull(r["delta_percent"]),
      };
    }),
    warnings: Array.isArray(d["warnings"]) ? d["warnings"].filter((x): x is string => typeof x === "string") : [],
  };
}

const JOB_STATUSES = ["queued", "running", "completed", "failed", "cancelled"] as const;

export function toJob(data: unknown): BenchmarkJob {
  const d = asRecord(data, "benchmark job");
  return {
    jobId: str(d["job_id"], "benchmark job"),
    status: JOB_STATUSES.find((s) => s === d["status"]) ?? "unknown",
    createdAt: new Date(str(d["created_at"], "benchmark job")),
    label: strOrNull(d["label"]),
    completedRuns: typeof d["completed_runs"] === "number" ? d["completed_runs"] : 0,
    totalRuns: typeof d["total_runs"] === "number" ? d["total_runs"] : 0,
    benchmarkId: strOrNull(d["benchmark_id"]),
    errorCode: strOrNull(d["error_code"]),
    attempts: typeof d["attempts"] === "number" ? d["attempts"] : 0,
  };
}

export function toJobList(data: unknown): BenchmarkJob[] {
  const d = asRecord(data, "job list");
  if (!Array.isArray(d["items"])) throw bad("job list");
  return d["items"].map(toJob);
}

const RUN_STATUSES = ["running", "completed", "failed", "cancelled"] as const;
const intOr0 = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);

export function toExperiment(data: unknown): Experiment {
  const d = asRecord(data, "experiment");
  const targets = d["sweep_targets"];
  return {
    experimentId: str(d["experiment_id"], "experiment"),
    name: str(d["name"], "experiment"),
    question: str(d["question"], "experiment"),
    kind: d["kind"] === "context_sweep" ? "context_sweep" : "repeat",
    createdAt: new Date(str(d["created_at"], "experiment")),
    warmupRuns: intOr0(d["warmup_runs"]),
    measuredRuns: intOr0(d["measured_runs"]),
    config: { ...rec(d["config"]) },
    promptSha256: strOrNull(d["prompt_sha256"]),
    promptChars: numOrNull(d["prompt_chars"]),
    sweepTargets: Array.isArray(targets) ? targets.filter((x): x is number => typeof x === "number") : null,
    sweepFillerVersion: strOrNull(d["sweep_filler_version"]),
    source: "live",
  };
}

export function toExperimentPage(data: unknown): ExperimentPage {
  const d = asRecord(data, "experiment list");
  if (!Array.isArray(d["items"]) || typeof d["total"] !== "number") throw bad("experiment list");
  return { items: d["items"].map(toExperiment), total: d["total"] };
}

export function toExperimentRun(data: unknown): ExperimentRun {
  const d = asRecord(data, "experiment run");
  const finished = strOrNull(d["finished_at"]);
  return {
    runId: str(d["run_id"], "experiment run"),
    experimentId: str(d["experiment_id"], "experiment run"),
    createdAt: new Date(str(d["created_at"], "experiment run")),
    finishedAt: finished === null ? null : new Date(finished),
    status: RUN_STATUSES.find((s) => s === d["status"]) ?? "unknown",
    errorCode: strOrNull(d["error_code"]),
    pointsPlanned: intOr0(d["points_planned"]),
    pointsDone: intOr0(d["points_done"]),
  };
}

export function toExperimentRunList(data: unknown): ExperimentRun[] {
  const d = asRecord(data, "experiment run list");
  if (!Array.isArray(d["items"])) throw bad("experiment run list");
  return d["items"].map(toExperimentRun);
}

function toPoint(data: unknown): ExperimentPoint {
  const d = asRecord(data, "experiment point");
  const kv = d["kv_cache_estimate"];
  const kvRec = typeof kv === "object" && kv !== null && !Array.isArray(kv) ? (kv as Json) : null;
  return {
    pointIndex: intOr0(d["point_index"]),
    label: str(d["label"], "experiment point"),
    targetPromptTokens: numOrNull(d["target_prompt_tokens"]),
    earlyStopRuns: intOr0(d["early_stop_runs"]),
    kvCacheEstimateBytes: kvRec !== null && kvRec["provenance"] === "derived" ? numOrNull(kvRec["bytes"]) : null,
    benchmark: toBenchmark(d["benchmark"]),
  };
}

export function toExperimentResults(data: unknown): ExperimentResults {
  const d = asRecord(data, "experiment results");
  if (!Array.isArray(d["points"])) throw bad("experiment results");
  return {
    experiment: toExperiment(d["experiment"]),
    run: toExperimentRun(d["run"]),
    points: d["points"].map(toPoint),
    warnings: Array.isArray(d["warnings"]) ? d["warnings"].filter((x): x is string => typeof x === "string") : [],
    percentileMethod: typeof d["percentile_method"] === "string" ? d["percentile_method"] : "",
  };
}


const EVAL_STATUSES = ["completed", "failed", "cancelled"] as const;
const PERCENTILE_KEYS = [
  ["p50", 5],
  ["p95", 20],
  ["p99", 100],
] as const;

function toEvalPercentiles(v: unknown, n: number): EvaluationSummary["ttftMs"] {
  const raw = typeof v === "object" && v !== null ? (v as Json) : {};
  const [p50, p95, p99] = PERCENTILE_KEYS.map(([key, need]) => toPercentile(raw[key], n, need));
  return { p50: p50 as PercentileResult, p95: p95 as PercentileResult, p99: p99 as PercentileResult };
}

function toEvaluationItem(v: unknown): EvaluationItem {
  const d = asRecord(v, "evaluation item");
  if (d["status"] !== "scored" && d["status"] !== "failed") throw bad("evaluation item");
  return {
    index: intOr0(d["index"]),
    status: d["status"],
    score: numOrNull(d["score"]),
    failureCode: strOrNull(d["failure_code"]),
    promptTokens: numOrNull(d["prompt_tokens"]),
    outputTokens: numOrNull(d["output_tokens"]),
    ttftMs: numOrNull(d["ttft_ms"]),
    totalMs: numOrNull(d["total_ms"]),
    outputSha256: strOrNull(d["output_sha256"]),
  };
}

function toEvaluationSummary(v: unknown): EvaluationSummary {
  const d = asRecord(v, "evaluation summary");
  const nScored = intOr0(d["n_scored"]);
  return {
    nItems: intOr0(d["n_items"]),
    nScored,
    nFailed: intOr0(d["n_failed"]),
    nNotRun: intOr0(d["n_not_run"]),
    scoreMean: numOrNull(d["score_mean"]),
    passRate: numOrNull(d["pass_rate"]),
    ttftMs: toEvalPercentiles(d["ttft_ms"], nScored),
    totalMs: toEvalPercentiles(d["total_ms"], nScored),
    ttftMsMean: numOrNull(d["ttft_ms_mean"]),
    totalMsMean: numOrNull(d["total_ms_mean"]),
    complete: d["complete"] === true,
  };
}

function toDatasetProvenance(v: unknown): DatasetProvenance {
  const d = asRecord(v, "dataset provenance");
  return {
    name: str(d["name"], "dataset provenance"),
    source: str(d["source"], "dataset provenance"),
    licence: str(d["licence"], "dataset provenance"),
    sha256: str(d["sha256"], "dataset provenance"),
    itemCount: intOr0(d["item_count"]),
  };
}

const stringMap = (v: unknown): Record<string, string> =>
  typeof v === "object" && v !== null && !Array.isArray(v)
    ? Object.fromEntries(Object.entries(v as Json).filter((e): e is [string, string] => typeof e[1] === "string"))
    : {};

export function toEvaluation(data: unknown): EvaluationRecord {
  const d = asRecord(data, "evaluation");
  if (!Array.isArray(d["items"])) throw bad("evaluation");
  return {
    evaluationId: str(d["evaluation_id"], "evaluation"),
    createdAt: new Date(str(d["created_at"], "evaluation")),
    label: strOrNull(d["label"]),
    status: EVAL_STATUSES.find((s) => s === d["status"]) ?? "unknown",
    errorCode: strOrNull(d["error_code"]),
    modelId: str(d["model_id"], "evaluation"),
    revision: str(d["revision"], "evaluation"),
    evaluatorName: str(d["evaluator_name"], "evaluation"),
    evaluatorVersion: str(d["evaluator_version"], "evaluation"),
    dataset: toDatasetProvenance(d["dataset"]),
    config: typeof d["config"] === "object" && d["config"] !== null ? (d["config"] as Record<string, unknown>) : {},
    items: d["items"].map(toEvaluationItem),
    summary: toEvaluationSummary(d["summary"]),
    environment: stringMap(d["environment"]),
    limitations: Array.isArray(d["limitations"]) ? d["limitations"].filter((x): x is string => typeof x === "string") : [],
    protocolVersion: str(d["protocol_version"], "evaluation"),
  };
}

export function toEvaluationPage(data: unknown): EvaluationPage {
  const d = asRecord(data, "evaluation list");
  if (!Array.isArray(d["items"]) || typeof d["total"] !== "number") throw bad("evaluation list");
  return { items: d["items"].map(toEvaluation), total: d["total"] };
}

export function toEvaluationJob(data: unknown): EvaluationJob {
  const d = asRecord(data, "evaluation job");
  return {
    jobId: str(d["job_id"], "evaluation job"),
    status: JOB_STATUSES.find((s) => s === d["status"]) ?? "unknown",
    createdAt: new Date(str(d["created_at"], "evaluation job")),
    label: strOrNull(d["label"]),
    completedItems: intOr0(d["completed_items"]),
    totalItems: intOr0(d["total_items"]),
    evaluationId: strOrNull(d["evaluation_id"]),
    errorCode: strOrNull(d["error_code"]),
  };
}

export function toEvaluationJobList(data: unknown): EvaluationJob[] {
  const d = asRecord(data, "evaluation job list");
  if (!Array.isArray(d["items"])) throw bad("evaluation job list");
  return d["items"].map(toEvaluationJob);
}

export function toEvaluationComparison(data: unknown): EvaluationComparison {
  const d = asRecord(data, "evaluation comparison");
  if (!Array.isArray(d["metrics"])) throw bad("evaluation comparison");
  return {
    a: str(d["a"], "evaluation comparison"),
    b: str(d["b"], "evaluation comparison"),
    metrics: d["metrics"].map((m) => {
      const r = asRecord(m, "evaluation metric");
      return {
        metric: str(r["metric"], "evaluation metric"),
        nA: intOr0(r["n_a"]),
        nB: intOr0(r["n_b"]),
        meanA: numOrNull(r["mean_a"]),
        meanB: numOrNull(r["mean_b"]),
        delta: numOrNull(r["delta"]),
        deltaPercent: numOrNull(r["delta_percent"]),
      };
    }),
    warnings: Array.isArray(d["warnings"]) ? d["warnings"].filter((x): x is string => typeof x === "string") : [],
  };
}

export function toEvaluators(data: unknown): EvaluatorInfo[] {
  const d = asRecord(data, "evaluator list");
  if (!Array.isArray(d["items"])) throw bad("evaluator list");
  return d["items"].map((e) => {
    const r = asRecord(e, "evaluator");
    return { name: str(r["name"], "evaluator"), version: str(r["version"], "evaluator"), limitations: str(r["limitations"], "evaluator") };
  });
}

export function toSampleDatasets(data: unknown): SampleDataset[] {
  const d = asRecord(data, "sample list");
  if (!Array.isArray(d["items"])) throw bad("sample list");
  return d["items"].map((e) => {
    const r = asRecord(e, "sample dataset");
    return {
      id: str(r["id"], "sample dataset"),
      name: str(r["name"], "sample dataset"),
      itemCount: intOr0(r["item_count"]),
      sha256: str(r["sha256"], "sample dataset"),
      source: str(r["source"], "sample dataset"),
      licence: str(r["licence"], "sample dataset"),
    };
  });
}

// ---- observability: only the documented fields are read; anything else is dropped ----

const num0 = (v: unknown): number => (finite(v) ? v : 0);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

function toLabels(v: unknown): Labels {
  const out: Record<string, string> = {};
  for (const [k, val] of Object.entries(rec(v))) if (typeof val === "string") out[k] = val;
  return out;
}

function toMetricSeries(v: unknown): MetricSeries {
  const d = asRecord(v, "metric");
  return { name: str(d["name"], "metric"), labels: toLabels(d["labels"]), value: num0(d["value"]) };
}

function toQuantile(v: unknown): Quantile {
  const d = rec(v);
  const reason = d["reason"] === "insufficient_samples" || d["reason"] === "above_range" ? d["reason"] : null;
  return { value: numOrNull(d["value"]), n: num0(d["n"]), requiredN: num0(d["required_n"]), reason };
}

function toHistogramSeries(v: unknown): HistogramSeries {
  const d = asRecord(v, "histogram");
  return {
    name: str(d["name"], "histogram"),
    labels: toLabels(d["labels"]),
    count: num0(d["count"]),
    sum: num0(d["sum"]),
    buckets: arr(d["buckets"]).map((b) => ({ le: num0(rec(b)["le"]), count: num0(rec(b)["count"]) })),
    p50: toQuantile(d["p50"]),
    p95: toQuantile(d["p95"]),
    p99: toQuantile(d["p99"]),
    method: typeof d["method"] === "string" ? d["method"] : "",
  };
}

export function toObservabilitySummary(data: unknown): ObservabilitySummary {
  const d = asRecord(data, "observability summary");
  return {
    startedAt: new Date(str(d["started_at"], "observability summary")),
    uptimeS: num0(d["uptime_s"]),
    counters: arr(d["counters"]).map(toMetricSeries),
    gauges: arr(d["gauges"]).map(toMetricSeries),
    histograms: arr(d["histograms"]).map(toHistogramSeries),
    internalErrors: num0(d["internal_errors"]),
    source: "live",
  };
}

function toFailureEvent(v: unknown): FailureEvent {
  const d = asRecord(v, "failure event");
  return {
    time: new Date(str(d["time"], "failure event")),
    requestId: str(d["request_id"], "failure event"),
    route: str(d["route"], "failure event"),
    method: str(d["method"], "failure event"),
    status: num0(d["status"]),
    errorCode: strOrNull(d["error_code"]),
    durationMs: num0(d["duration_ms"]),
  };
}

export function toFailureEventPage(data: unknown): FailureEventPage {
  const d = asRecord(data, "failure events");
  return { items: arr(d["items"]).map(toFailureEvent), dropped: num0(d["dropped"]), capacity: num0(d["capacity"]), source: "live" };
}

export function toBaseline(data: unknown): Baseline {
  const d = asRecord(data, "baseline");
  const createdAt = new Date(str(d["created_at"], "baseline"));
  if (Number.isNaN(createdAt.getTime())) throw bad("baseline");
  return { name: str(d["name"], "baseline"), benchmarkId: str(d["benchmark_id"], "baseline"), createdAt };
}

export function toBaselineList(data: unknown): Baseline[] {
  const d = asRecord(data, "baselines");
  if (!Array.isArray(d["items"])) throw bad("baselines");
  return d["items"].map(toBaseline);
}

const VERDICTS: readonly RegressionVerdict[] = ["regression", "improvement", "no_detectable_change", "insufficient_data"];
const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

function toJudgement(data: unknown): MetricJudgement {
  const m = asRecord(data, "regression metric");
  const verdict = str(m["verdict"], "regression metric") as RegressionVerdict;
  if (!VERDICTS.includes(verdict)) throw bad("regression metric");
  return {
    metric: str(m["metric"], "regression metric") as BenchmarkMetricKey,
    direction: m["direction"] === "higher" ? "higher" : "lower",
    nBaseline: typeof m["n_baseline"] === "number" ? m["n_baseline"] : 0,
    nCandidate: typeof m["n_candidate"] === "number" ? m["n_candidate"] : 0,
    medianBaseline: numOrNull(m["median_baseline"]),
    medianCandidate: numOrNull(m["median_candidate"]),
    difference: numOrNull(m["difference"]),
    differencePercent: numOrNull(m["difference_percent"]),
    intervalLow: numOrNull(m["interval_low"]),
    intervalHigh: numOrNull(m["interval_high"]),
    verdict,
  };
}

const MATRIX_STATUSES = ["queued", "running", "completed", "failed", "cancelled"] as const;
const VARIANT_STATUSES = ["pending", "running", "completed", "failed", "cancelled", "skipped"] as const;

function toAgreement(data: unknown): Agreement | null {
  if (data === null || data === undefined) return null;
  const a = asRecord(data, "matrix agreement");
  return {
    exactMatch: a["exact_match"] === true,
    commonPrefixTokens: typeof a["common_prefix_tokens"] === "number" ? a["common_prefix_tokens"] : 0,
    outputTokens: typeof a["output_tokens"] === "number" ? a["output_tokens"] : 0,
    referenceTokens: typeof a["reference_tokens"] === "number" ? a["reference_tokens"] : 0,
    positionAgreement: typeof a["position_agreement"] === "number" ? a["position_agreement"] : 0,
  };
}

function toMedians(data: unknown): MatrixVariant["medians"] {
  if (typeof data !== "object" || data === null) return null;
  const m = data as Json;
  return { ttft_ms: numOrNull(m["ttft_ms"]), tpot_ms: numOrNull(m["tpot_ms"]), total_ms: numOrNull(m["total_ms"]), decode_tps: numOrNull(m["decode_tps"]) };
}

function toVariant(data: unknown): MatrixVariant {
  const v = asRecord(data, "matrix variant");
  const status = str(v["status"], "matrix variant") as VariantStatus;
  if (!VARIANT_STATUSES.includes(status)) throw bad("matrix variant");
  return {
    precision: str(v["precision"], "matrix variant"),
    status,
    resolvedDtype: typeof v["resolved_dtype"] === "string" ? v["resolved_dtype"] : null,
    benchmarkId: typeof v["benchmark_id"] === "string" ? v["benchmark_id"] : null,
    errorCode: typeof v["error_code"] === "string" ? v["error_code"] : null,
    agreement: toAgreement(v["agreement"]),
    deterministic: typeof v["deterministic"] === "boolean" ? v["deterministic"] : null,
    speed: Array.isArray(v["speed"]) ? v["speed"].map(toJudgement) : null,
    medians: toMedians(v["medians"]),
    lengthsDiffer: typeof v["lengths_differ"] === "boolean" ? v["lengths_differ"] : null,
  };
}

export function toMatrix(data: unknown): MatrixResult {
  const d = asRecord(data, "matrix");
  if (!Array.isArray(d["variants"])) throw bad("matrix");
  const status = str(d["status"], "matrix") as MatrixStatus;
  if (!MATRIX_STATUSES.includes(status)) throw bad("matrix");
  return {
    matrixId: str(d["matrix_id"], "matrix"),
    status,
    createdAt: new Date(str(d["created_at"], "matrix")),
    finishedAt: typeof d["finished_at"] === "string" ? new Date(d["finished_at"]) : null,
    errorCode: typeof d["error_code"] === "string" ? d["error_code"] : null,
    promptSha256: str(d["prompt_sha256"], "matrix"),
    promptChars: typeof d["prompt_chars"] === "number" ? d["prompt_chars"] : 0,
    config: typeof d["config"] === "object" && d["config"] !== null ? (d["config"] as Record<string, unknown>) : {},
    variants: d["variants"].map(toVariant),
  };
}

export function toMatrixList(data: unknown): MatrixResult[] {
  const d = asRecord(data, "matrix list");
  if (!Array.isArray(d["items"])) throw bad("matrix list");
  return d["items"].map(toMatrix);
}

export function toRegression(data: unknown): RegressionResult {
  const d = asRecord(data, "regression");
  if (!Array.isArray(d["metrics"])) throw bad("regression");
  return {
    baselineName: str(d["baseline_name"], "regression"),
    baselineId: str(d["baseline_id"], "regression"),
    candidateId: str(d["candidate_id"], "regression"),
    tolerancePercent: typeof d["tolerance_percent"] === "number" ? d["tolerance_percent"] : 0,
    method: str(d["method"], "regression"),
    confidence: typeof d["confidence"] === "number" ? d["confidence"] : 0,
    resamples: typeof d["resamples"] === "number" ? d["resamples"] : 0,
    comparable: d["comparable"] === true,
    reasons: strings(d["reasons"]),
    warnings: strings(d["warnings"]),
    metrics: d["metrics"].map(toJudgement),
  };
}

export function toCost(data: unknown): CostResult {
  const d = asRecord(data, "cost");
  return {
    benchmarkId: str(d["benchmark_id"], "cost"),
    estimate: d["estimate"] === true,
    hourlyPrice: typeof d["hourly_price"] === "number" ? d["hourly_price"] : 0,
    currency: str(d["currency"], "cost"),
    nObservations: typeof d["n_observations"] === "number" ? d["n_observations"] : 0,
    meanDecodeTps: numOrNull(d["mean_decode_tps"]),
    meanTotalMs: numOrNull(d["mean_total_ms"]),
    costPerMillionOutputTokens: numOrNull(d["cost_per_million_output_tokens"]),
    costPerRequest: numOrNull(d["cost_per_request"]),
    assumptions: strings(d["assumptions"]),
    environment: stringMap(d["environment"]),
  };
}
