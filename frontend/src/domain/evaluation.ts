import { LABEL_PATTERN, type JobStatus, type PercentileResult } from "./benchmark";
import { type GenerateRequest, validateGenerateRequest } from "./generation";

export interface EvaluatorInfo {
  name: string;
  version: string;
  limitations: string;
}

export interface SampleDataset {
  id: string;
  name: string;
  itemCount: number;
  sha256: string;
  source: string;
  licence: string;
}

export interface DatasetProvenance {
  name: string;
  source: string;
  licence: string;
  sha256: string;
  itemCount: number;
}

/** One dataset item's result. Scores, counts, timings and a hash only: never any text. */
export interface EvaluationItem {
  index: number;
  status: "scored" | "failed";
  score: number | null;
  failureCode: string | null;
  promptTokens: number | null;
  outputTokens: number | null;
  ttftMs: number | null;
  totalMs: number | null;
  outputSha256: string | null;
}

export interface EvaluationSummary {
  nItems: number;
  nScored: number;
  nFailed: number;
  nNotRun: number;
  /** Mean over scored items only; null when none were scored (never 0). */
  scoreMean: number | null;
  passRate: number | null;
  ttftMs: { p50: PercentileResult; p95: PercentileResult; p99: PercentileResult };
  totalMs: { p50: PercentileResult; p95: PercentileResult; p99: PercentileResult };
  ttftMsMean: number | null;
  totalMsMean: number | null;
  /** false for a cancelled or failed run: it is shown as incomplete and cannot be compared. */
  complete: boolean;
}

export interface EvaluationRecord {
  evaluationId: string;
  createdAt: Date;
  label: string | null;
  status: "completed" | "failed" | "cancelled" | "unknown";
  errorCode: string | null;
  modelId: string;
  revision: string;
  evaluatorName: string;
  evaluatorVersion: string;
  dataset: DatasetProvenance;
  config: Record<string, unknown>;
  items: EvaluationItem[];
  summary: EvaluationSummary;
  environment: Record<string, string>;
  limitations: string[];
  protocolVersion: string;
}

export interface EvaluationPage {
  items: EvaluationRecord[];
  total: number;
}

/** A background evaluation job. Counts, label and IDs only. */
export interface EvaluationJob {
  jobId: string;
  status: JobStatus;
  createdAt: Date;
  label: string | null;
  completedItems: number;
  totalItems: number;
  evaluationId: string | null;
  errorCode: string | null;
}

export interface EvaluationMetricComparison {
  metric: string;
  nA: number;
  nB: number;
  meanA: number | null;
  meanB: number | null;
  delta: number | null;
  deltaPercent: number | null;
}

export interface EvaluationComparison {
  a: string;
  b: string;
  metrics: EvaluationMetricComparison[];
  warnings: string[];
}

export interface DatasetProvenanceInput {
  name: string;
  source: string;
  licence: string;
}

/** Exactly one of `dataset` (JSON Lines text, held only until the request is sent) or `sampleDataset`. */
export interface EvaluationRequest extends Omit<GenerateRequest, "prompt"> {
  dataset: string | null;
  sampleDataset: string | null;
  provenance: DatasetProvenanceInput | null;
  evaluator: string;
  label: string | null;
}

export const scoreText = (mean: number | null): string => (mean === null ? "—" : mean.toFixed(2));

export const isEvaluationJobActive = (job: EvaluationJob | null | undefined): boolean => job?.status === "queued" || job?.status === "running";

export function validateEvaluationRequest(r: EvaluationRequest): string[] {
  const problems = validateGenerateRequest({ ...r, prompt: "x" }).filter((p) => !p.startsWith("Prompt"));
  if ((r.dataset === null) === (r.sampleDataset === null)) problems.push("Choose either a sample dataset or paste your own dataset.");
  if (r.dataset !== null) {
    if (r.dataset.trim().length === 0) problems.push("The dataset must not be empty.");
    const p = r.provenance;
    if (p === null || [p.name, p.source, p.licence].some((v) => v.trim().length === 0)) {
      problems.push("A pasted dataset needs a name, a source and a licence.");
    }
  }
  if (r.evaluator.trim().length === 0) problems.push("Choose an evaluator.");
  if (r.label !== null && !LABEL_PATTERN.test(r.label)) {
    problems.push("Label must start with a letter or digit and use only letters, digits, spaces, dots, dashes or underscores (max 64 characters).");
  }
  return problems;
}

const oneDecimal = (v: number): string => new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(v);

/** "p50 50.0 · p95 n/a (insufficient samples: 2 of 20 needed) · p99 … ms". Never renders an insufficient percentile as a number. */
export function formatEvalPercentiles(p: EvaluationSummary["ttftMs"], unit: string): string {
  const parts = (["p50", "p95", "p99"] as const).map((key) => {
    const r = p[key];
    if (r.value !== null && Number.isFinite(r.value)) return `${key} ${oneDecimal(r.value)}`;
    if (r.reason === "insufficient_samples") return `${key} n/a (insufficient samples: ${r.n} of ${r.requiredN} needed)`;
    return `${key} n/a`;
  });
  return `${parts.join(" · ")} ${unit}`;
}

/** A signed delta with percent; never Infinity or NaN. Scores have no unit and two decimals. */
export function evaluationDeltaText(m: EvaluationMetricComparison): string {
  if (m.delta === null || !Number.isFinite(m.delta)) return "n/a";
  const isScore = m.metric === "score" || m.metric === "pass_rate";
  const sign = m.delta > 0 ? "+" : "";
  const value = isScore ? m.delta.toFixed(2) : `${oneDecimal(m.delta)} ms`;
  const percent = m.deltaPercent === null || !Number.isFinite(m.deltaPercent) ? "n/a" : `${m.deltaPercent > 0 ? "+" : ""}${m.deltaPercent.toFixed(1)}%`;
  return `${sign}${value} (${percent})`;
}

export const evaluationMeanText = (m: EvaluationMetricComparison, v: number | null): string =>
  v === null || !Number.isFinite(v) ? "n/a" : m.metric === "score" || m.metric === "pass_rate" ? v.toFixed(2) : `${oneDecimal(v)} ms`;
