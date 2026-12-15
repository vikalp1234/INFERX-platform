import type { BenchmarkMetricKey, BenchmarkObservation } from "./benchmark";
import type { ExperimentPoint } from "./experiment";

export type PointMetric = Extract<BenchmarkMetricKey, "ttft_ms" | "tpot_ms" | "total_ms">;
export const POINT_METRICS: readonly PointMetric[] = ["ttft_ms", "tpot_ms", "total_ms"];

const PICK: Record<PointMetric, (o: BenchmarkObservation) => number | null> = {
  ttft_ms: (o) => o.ttftMs,
  tpot_ms: (o) => o.tpotMs,
  total_ms: (o) => o.totalMs,
};

export interface StripColumn {
  pointIndex: number;
  label: string;
  /** Every raw observation (never aggregated or trimmed). */
  values: number[];
  /** The API's percentile value, or null when there were too few samples: then no marker is drawn. */
  p50: number | null;
  p95: number | null;
}

export function stripSeries(points: readonly ExperimentPoint[], metric: PointMetric): StripColumn[] {
  return points.map((p) => {
    const percentiles = p.benchmark.summaries[metric].percentiles;
    return {
      pointIndex: p.pointIndex,
      label: p.label,
      values: p.benchmark.observations.map(PICK[metric]).filter((v): v is number => v !== null && Number.isFinite(v)),
      p50: percentiles.p50.value,
      p95: percentiles.p95.value,
    };
  });
}

export interface ContextRow {
  label: string;
  observedTokens: number;
  medianTtftMs: number | null;
  medianTotalMs: number | null;
}

/** Median latency against the observed prompt length, ordered by length. */
export function contextSeries(points: readonly ExperimentPoint[]): ContextRow[] {
  return points
    .map((p) => ({
      label: p.label,
      observedTokens: p.benchmark.promptTokens,
      medianTtftMs: p.benchmark.summaries.ttft_ms.median,
      medianTotalMs: p.benchmark.summaries.total_ms.median,
    }))
    .sort((a, b) => a.observedTokens - b.observedTokens);
}
