import type { GenerateRequest } from "./generation";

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

export interface MetricSummary {
  n: number;
  min: number | null;
  mean: number | null;
  median: number | null;
  max: number | null;
}

export type BenchmarkMetricKey = "ttft_ms" | "tpot_ms" | "decode_tps" | "total_ms";

export interface BenchmarkRecord {
  benchmarkId: string;
  createdAt: Date;
  label: string | null;
  status: "completed" | "failed" | "unknown";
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
