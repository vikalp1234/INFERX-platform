import { type GenerateRequest, validateGenerateRequest } from "./generation";

export interface BenchmarkRequest extends GenerateRequest {
  warmupRuns: number;
  measuredRuns: number;
  label: string | null;
}

export interface BenchmarkObservation {
  index: number;
  outputTokens: number;
  ttftMs: number | null;
  tpotMs: number | null;
  decodeTps: number | null;
  totalMs: number;
  tokenOffsetsNs: number[];
}

export interface PercentileResult {
  value: number | null;
  n: number;
  requiredN: number;
  reason: "insufficient_samples" | null;
}

export interface MetricSummary {
  n: number;
  min: number | null;
  mean: number | null;
  median: number | null;
  max: number | null;
  percentiles: { p50: PercentileResult; p95: PercentileResult; p99: PercentileResult };
  /** Count outside 1.5 x IQR (reported, never removed); null below 8 samples. */
  outliers: number | null;
}

export type BenchmarkMetricKey = "ttft_ms" | "tpot_ms" | "decode_tps" | "total_ms";

/** Process and machine resources sampled during the measured runs (inferx-bench-2). */
export interface ResourceSummary {
  intervalMs: number;
  samples: number;
  /** Percent of one core; can exceed 100. */
  processCpuPercentMean: number | null;
  processCpuPercentMax: number | null;
  processRssMbStart: number;
  processRssMbMax: number;
  processRssMbEnd: number;
  systemCpuPercentMean: number | null;
  systemRamTotalMb: number;
  systemRamAvailableMbMin: number;
  cpuCount: number;
  gpu: "not captured";
  /** Exception type name if sampling failed part-way. */
  error: string | null;
}

export interface BenchmarkRecord {
  benchmarkId: string;
  createdAt: Date;
  label: string | null;
  status: "completed" | "failed" | "cancelled" | "unknown";
  errorCode: string | null;
  modelId: string;
  revision: string;
  promptTokens: number;
  config: Record<string, unknown>;
  warmupRuns: number;
  measuredRuns: number;
  observations: BenchmarkObservation[];
  summaries: Record<BenchmarkMetricKey, MetricSummary>;
  environment: Record<string, string>;
  limitations: string[];
  source: "live" | "demo";
  /** null = legacy v1.x basic benchmark (no protocol). */
  protocolVersion: string | null;
  promptSha256: string | null;
  promptChars: number | null;
  percentileMethod: string;
  /** null = not captured (earlier protocol version, or sampling was off). */
  resources: ResourceSummary | null;
}

export interface MetricComparison {
  metric: BenchmarkMetricKey;
  nA: number;
  nB: number;
  meanA: number | null;
  meanB: number | null;
  delta: number | null;
  deltaPercent: number | null;
}

export interface BenchmarkComparison {
  a: string;
  b: string;
  metrics: MetricComparison[];
  warnings: string[];
}

export interface BenchmarkPage {
  items: BenchmarkRecord[];
  total: number;
}

export interface ExportedFile {
  filename: string;
  mime: string;
  content: string;
}

export const BENCHMARK_METRICS: readonly BenchmarkMetricKey[] = ["ttft_ms", "tpot_ms", "decode_tps", "total_ms"];

export const MAX_WARMUP_RUNS = 5;
export const MAX_MEASURED_RUNS = 200;
/** Same pattern the server enforces for labels. */
export const LABEL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$/;

export function validateBenchmarkRequest(r: BenchmarkRequest): string[] {
  const problems = validateGenerateRequest(r);
  if (!Number.isInteger(r.warmupRuns) || r.warmupRuns < 0 || r.warmupRuns > MAX_WARMUP_RUNS) {
    problems.push(`Number of warm-up runs must be an integer from 0 to ${MAX_WARMUP_RUNS}.`);
  }
  if (!Number.isInteger(r.measuredRuns) || r.measuredRuns < 1 || r.measuredRuns > MAX_MEASURED_RUNS) {
    problems.push(`Number of measured runs must be an integer from 1 to ${MAX_MEASURED_RUNS}.`);
  }
  if (r.label !== null && !LABEL_PATTERN.test(r.label)) {
    problems.push("Label must start with a letter or digit and use only letters, digits, spaces, dots, dashes or underscores (max 64 characters).");
  }
  return problems;
}

export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled" | "unknown";

/** A background benchmark job. Holds counts, label and IDs only (never prompt text). */
export interface BenchmarkJob {
  jobId: string;
  status: JobStatus;
  createdAt: Date;
  label: string | null;
  completedRuns: number;
  totalRuns: number;
  benchmarkId: string | null;
  errorCode: string | null;
  /** Worker attempts started so far; 0 when the job ran inside the API process. */
  attempts: number;
}

/** Shown when no standalone benchmark worker is connected. */
export const WORKER_UNAVAILABLE_TEXT = "No benchmark worker is connected. Start one with python -m app.worker, or use the default in-process mode.";

/** Plain-words reason for a failed job, so the page does not show a bare error code. */
export function jobFailureMessage(code: string | null): string {
  switch (code) {
    case "worker_crashed":
      return "The benchmark worker crashed. The API is still running.";
    case "worker_timeout":
      return "The benchmark worker stopped responding or exceeded its time limit.";
    case "worker_unavailable":
      return WORKER_UNAVAILABLE_TEXT;
    case "interrupted":
      return "The API restarted while this benchmark was running, so it was stopped.";
    default:
      return `The benchmark failed (${code ?? "unknown error"}).`;
  }
}

export const isJobActive = (job: BenchmarkJob | null | undefined): boolean => job?.status === "queued" || job?.status === "running";
