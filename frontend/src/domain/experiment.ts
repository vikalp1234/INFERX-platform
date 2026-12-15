import { type BenchmarkRecord, MAX_MEASURED_RUNS, MAX_WARMUP_RUNS } from "./benchmark";
import { MAX_NEW_TOKENS } from "./generation";

export type ExperimentKind = "repeat" | "context_sweep";

/** Same targets the server accepts for a context sweep. */
export const SWEEP_TARGET_TOKENS = [16, 32, 64, 128, 256, 512, 768] as const;
/** Same pattern the server enforces for experiment names. */
export const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$/;
export const MAX_QUESTION_CHARS = 500;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0009\u000b-\u001f\u007f]/;

export interface Experiment {
  experimentId: string;
  name: string;
  question: string;
  kind: ExperimentKind;
  createdAt: Date;
  warmupRuns: number;
  measuredRuns: number;
  config: Record<string, unknown>;
  /** Identity of the repeat prompt; the text itself is never stored. */
  promptSha256: string | null;
  promptChars: number | null;
  sweepTargets: number[] | null;
  sweepFillerVersion: string | null;
  source: "live" | "demo";
}

export interface ExperimentRequest {
  name: string;
  question: string;
  kind: ExperimentKind;
  prompt: string | null;
  sweepTargets: number[] | null;
  warmupRuns: number;
  measuredRuns: number;
  maxNewTokens: number | null;
}

export type ExperimentRunStatus = "running" | "completed" | "failed" | "cancelled" | "unknown";

export interface ExperimentRun {
  runId: string;
  experimentId: string;
  createdAt: Date;
  finishedAt: Date | null;
  status: ExperimentRunStatus;
  errorCode: string | null;
  pointsPlanned: number;
  pointsDone: number;
}

export interface ExperimentPoint {
  pointIndex: number;
  label: string;
  targetPromptTokens: number | null;
  earlyStopRuns: number;
  /** Derived from the model architecture, never measured; null when unavailable. */
  kvCacheEstimateBytes: number | null;
  benchmark: BenchmarkRecord;
}

export interface ExperimentResults {
  experiment: Experiment;
  run: ExperimentRun;
  points: ExperimentPoint[];
  warnings: string[];
  percentileMethod: string;
}

export interface ExperimentPage {
  items: Experiment[];
  total: number;
}

export const isRunActive = (r: ExperimentRun | null | undefined): boolean => r?.status === "running";

export function validateExperimentRequest(r: ExperimentRequest): string[] {
  const problems: string[] = [];
  if (!NAME_PATTERN.test(r.name)) {
    problems.push("Name must start with a letter or digit and use only letters, digits, spaces, dots, dashes or underscores (max 64 characters).");
  }
  if (r.question.length < 1 || r.question.length > MAX_QUESTION_CHARS || CONTROL.test(r.question)) {
    problems.push(`Question must be 1 to ${MAX_QUESTION_CHARS} characters without control characters.`);
  }
  if (r.kind === "repeat") {
    if (r.prompt === null || r.prompt.trim() === "") problems.push("A repeat experiment needs a prompt.");
    if (r.sweepTargets !== null) problems.push("A repeat experiment takes no sweep targets.");
  } else {
    if (r.prompt !== null) problems.push("A context sweep builds its own prompts; do not enter a prompt.");
    const targets = r.sweepTargets ?? [];
    const allowed = targets.every((t) => (SWEEP_TARGET_TOKENS as readonly number[]).includes(t));
    if (targets.length < 1 || targets.length > SWEEP_TARGET_TOKENS.length || !allowed || new Set(targets).size !== targets.length) {
      problems.push("Choose 1 to 7 distinct sweep targets from 16, 32, 64, 128, 256, 512 and 768 tokens.");
    }
  }
  if (!Number.isInteger(r.warmupRuns) || r.warmupRuns < 0 || r.warmupRuns > MAX_WARMUP_RUNS) {
    problems.push(`Number of warm-up runs must be an integer from 0 to ${MAX_WARMUP_RUNS}.`);
  }
  if (!Number.isInteger(r.measuredRuns) || r.measuredRuns < 1 || r.measuredRuns > MAX_MEASURED_RUNS) {
    problems.push(`Number of measured runs must be an integer from 1 to ${MAX_MEASURED_RUNS}.`);
  }
  if (r.maxNewTokens !== null && (!Number.isInteger(r.maxNewTokens) || r.maxNewTokens < 1 || r.maxNewTokens > MAX_NEW_TOKENS)) {
    problems.push(`Max new tokens must be an integer from 1 to ${MAX_NEW_TOKENS}.`);
  }
  return problems;
}
