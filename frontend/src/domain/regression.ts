import type { BenchmarkMetricKey } from "./benchmark";

export type RegressionVerdict = "regression" | "improvement" | "no_detectable_change" | "insufficient_data";

export interface Baseline {
  name: string;
  benchmarkId: string;
  createdAt: Date;
}

export interface MetricJudgement {
  metric: BenchmarkMetricKey;
  direction: "lower" | "higher";
  nBaseline: number;
  nCandidate: number;
  medianBaseline: number | null;
  medianCandidate: number | null;
  difference: number | null;
  differencePercent: number | null;
  intervalLow: number | null;
  intervalHigh: number | null;
  verdict: RegressionVerdict;
}

export interface RegressionResult {
  baselineName: string;
  baselineId: string;
  candidateId: string;
  tolerancePercent: number;
  method: string;
  confidence: number;
  resamples: number;
  comparable: boolean;
  reasons: string[];
  warnings: string[];
  metrics: MetricJudgement[];
}

export interface CostResult {
  benchmarkId: string;
  estimate: boolean;
  hourlyPrice: number;
  currency: string;
  nObservations: number;
  meanDecodeTps: number | null;
  meanTotalMs: number | null;
  costPerMillionOutputTokens: number | null;
  costPerRequest: number | null;
  assumptions: string[];
  environment: Record<string, string>;
}
