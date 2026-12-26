import type { BenchmarkMetricKey } from "./benchmark";
import type { MetricJudgement } from "./regression";

export type MatrixStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type VariantStatus = "pending" | "running" | "completed" | "failed" | "cancelled" | "skipped";

/** How far a variant's output agrees with the float32 reference on one prompt (not accuracy). */
export interface Agreement {
  exactMatch: boolean;
  commonPrefixTokens: number;
  outputTokens: number;
  referenceTokens: number;
  positionAgreement: number;
}

export interface MatrixVariant {
  precision: string;
  status: VariantStatus;
  resolvedDtype: string | null;
  benchmarkId: string | null;
  errorCode: string | null;
  agreement: Agreement | null;
  deterministic: boolean | null;
  speed: MetricJudgement[] | null;
  /** Medians of this variant's record; null until it is measured (and in list results). */
  medians: Record<BenchmarkMetricKey, number | null> | null;
  /** True when its outputs are not the reference's length, so total time is not compared. */
  lengthsDiffer: boolean | null;
}

export interface MatrixResult {
  matrixId: string;
  status: MatrixStatus;
  createdAt: Date;
  finishedAt: Date | null;
  errorCode: string | null;
  promptSha256: string;
  promptChars: number;
  config: Record<string, unknown>;
  variants: MatrixVariant[];
}

export interface MatrixInput {
  prompt: string;
  maxNewTokens: number;
  warmupRuns: number;
  measuredRuns: number;
  precisions: string[];
}

export const isMatrixActive = (m: MatrixResult | null | undefined): boolean => m != null && (m.status === "queued" || m.status === "running");
