import type { InferxApi } from "../../application/ports/inferx-api";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import type { MatrixResult } from "../../domain/matrix";
import type { Baseline, CostResult, RegressionResult } from "../../domain/regression";
import type { BenchmarkComparison, BenchmarkJob, BenchmarkMetricKey, BenchmarkPage, BenchmarkRecord, ExportedFile } from "../../domain/benchmark";
import { BENCHMARK_METRICS } from "../../domain/benchmark";
import type { EvaluationComparison, EvaluationJob, EvaluationPage, EvaluationRecord, EvaluatorInfo, SampleDataset } from "../../domain/evaluation";
import type { Experiment, ExperimentPage, ExperimentResults, ExperimentRun } from "../../domain/experiment";
import type { GenerateRequest, StreamEvent } from "../../domain/generation";
import type { RunDetail, RunPage, RunQuery } from "../../domain/run";
import type { TokenizeResult } from "../../domain/tokenize";
import type { FailureEventPage, ObservabilitySummary } from "../../domain/observability";
import type { SystemResources } from "../../domain/resources";
import { DEMO_BENCHMARKS, DEMO_EVALUATIONS, DEMO_EVALUATORS, DEMO_FAILURE_EVENTS, DEMO_OBSERVABILITY, DEMO_SAMPLES, DEMO_EXPERIMENTS, DEMO_EXPERIMENT_RESULTS, DEMO_DATA_NOTICE, DEMO_RUNS, DEMO_STREAM_TEXT, DEMO_SYSTEM_RESOURCES, demoOffsetsNs } from "./fixtures";

const STATUS: ModelStatus = {
  loaded: true,
  state: "ready",
  modelId: "demo/sample-model",
  revision: "demo",
  controlEnabled: false,
  // A labelled demo engine, never a claim about a real one.
  engine: {
    name: "demo",
    version: "0",
    precisions: [],
    capabilities: { streaming: true, cancellation: true, seed: true, top_k: true, top_p: true, repetition_penalty: true, token_timings: true, kv_cache_estimate: true, batching: false, quantization: false },
  },
};

const refused = () => new ApiError("demo_mode", "Model control is unavailable in demo mode.", 0);
const matrixRefused = () => new ApiError("demo_mode", "Precision matrices are unavailable in demo mode.", 0);
const analysisRefused = () => new ApiError("demo_mode", "Regression checks and cost estimates are unavailable in demo mode.", 0);
const benchmarkRefused = () => new ApiError("demo_mode", "Benchmarks cannot be run or deleted in demo mode.", 0);

const evaluationRefused = () => new ApiError("demo_mode", "Evaluations cannot be run in demo mode.", 0);
const unknownEvaluation = () => new ApiError("evaluation_not_found", "evaluation not found", 404);

const experimentRefused = () => new ApiError("demo_mode", "Experiments cannot be created, run, deleted or downloaded in demo mode.", 0);
const unknownExperiment = () => new ApiError("experiment_not_found", "experiment not found", 404);
const unknownRun = () => new ApiError("experiment_run_not_found", "experiment run not found", 404);

function comparisonWarnings(a: BenchmarkRecord, b: BenchmarkRecord): string[] {
  const found: string[] = [];
  const checks: [boolean, string][] = [
    [a.modelId !== b.modelId, "model differs between the two benchmarks"],
    [a.revision !== b.revision, "model revision differs between the two benchmarks"],
    [a.promptTokens !== b.promptTokens, "prompt token counts differ"],
    [a.protocolVersion !== b.protocolVersion, "protocol version differs between the two benchmarks"],
    [a.promptSha256 !== null && b.promptSha256 !== null && a.promptSha256 !== b.promptSha256, "prompt differs between the two benchmarks (hash)"],
    [JSON.stringify(a.config) !== JSON.stringify(b.config), "generation config differs"],
    [JSON.stringify(a.environment) !== JSON.stringify(b.environment), "environment differs"],
    [a.measuredRuns !== b.measuredRuns, "requested measured run counts differ"],
    [a.status === "failed", "benchmark A failed part-way; its observations are incomplete"],
    [b.status === "failed", "benchmark B failed part-way; its observations are incomplete"],
  ];
  for (const [bad, message] of checks) if (bad) found.push(message);
  if (Math.min(a.observations.length, b.observations.length) < 3) {
    found.push("fewer than 3 observations in at least one benchmark");
  }
  return found;
}

/** Serves labelled synthetic data. Never talks to a network. */
export class DemoInferxApi implements InferxApi {
  readonly mode = "demo" as const;

  getModelStatus(): Promise<ModelStatus> {
    return Promise.resolve({ ...STATUS });
  }

  loadModel(): Promise<ModelStatus> {
    return Promise.reject(refused());
  }

  unloadModel(): Promise<ModelStatus> {
    return Promise.reject(refused());
  }

  listRuns(query: RunQuery): Promise<RunPage> {
    const newestFirst = [...DEMO_RUNS].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
    const filtered = query.status ? newestFirst.filter((r) => r.status === query.status) : newestFirst;
    return Promise.resolve({ items: filtered.slice(query.offset, query.offset + query.limit), total: filtered.length });
  }

  getRun(requestId: string): Promise<RunDetail> {
    const run = DEMO_RUNS.find((r) => r.requestId === requestId);
    if (!run) return Promise.reject(new ApiError("run_not_found", "run not found", 404));
    return Promise.resolve({ ...run, tokenOffsetsNs: demoOffsetsNs(run), config: { note: "synthetic demo run" } });
  }

  tokenize(prompt: string): Promise<TokenizeResult> {
    const words = prompt.split(/\s+/).filter((w) => w.length > 0);
    return Promise.resolve({ tokenCount: words.length, tokens: words.map((text, id) => ({ id, text })) });
  }

  async *streamGenerate(_req: GenerateRequest, signal: AbortSignal): AsyncGenerator<StreamEvent> {
    const words = DEMO_STREAM_TEXT.match(/\S+\s*/g) ?? [];
    for (const [index, text] of words.entries()) {
      await new Promise((resolve) => setTimeout(resolve, 1));
      if (signal.aborted) return;
      yield { type: "token", index, text };
    }
    const demo = (value: number) => ({ value, provenance: "demo" as const });
    yield {
      type: "done",
      requestId: "demo-stream",
      finishReason: "stop",
      promptTokens: 4,
      outputTokens: words.length,
      metrics: { ttft: demo(62), tpot: demo(25), decodeTps: demo(40), total: demo(62 + 25 * (words.length - 1)), kvCacheBytes: demo(1_048_576) },
    };
  }

  runBenchmark(): Promise<BenchmarkRecord> {
    return Promise.reject(benchmarkRefused());
  }

  startBenchmarkJob(): Promise<BenchmarkJob> {
    return Promise.reject(benchmarkRefused());
  }

  getBenchmarkJob(): Promise<BenchmarkJob> {
    return Promise.reject(new ApiError("benchmark_job_not_found", "benchmark job not found", 404));
  }

  listBenchmarkJobs(): Promise<BenchmarkJob[]> {
    return Promise.resolve([]);
  }

  cancelBenchmarkJob(): Promise<BenchmarkJob> {
    return Promise.reject(benchmarkRefused());
  }

  listBenchmarks(p: { limit: number; offset: number }): Promise<BenchmarkPage> {
    const newestFirst = [...DEMO_BENCHMARKS].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
    return Promise.resolve({ items: newestFirst.slice(p.offset, p.offset + p.limit), total: newestFirst.length });
  }

  private find(id: string): BenchmarkRecord {
    const found = DEMO_BENCHMARKS.find((b) => b.benchmarkId === id);
    if (!found) throw new ApiError("benchmark_not_found", "benchmark not found", 404);
    return found;
  }

  getBenchmark(id: string): Promise<BenchmarkRecord> {
    try {
      return Promise.resolve(this.find(id));
    } catch (e) {
      return Promise.reject(e);
    }
  }

  putBaseline(): Promise<Baseline> {
    return Promise.reject(analysisRefused());
  }

  listBaselines(): Promise<Baseline[]> {
    return Promise.resolve([]);
  }

  deleteBaseline(): Promise<void> {
    return Promise.reject(analysisRefused());
  }

  checkRegression(): Promise<RegressionResult> {
    return Promise.reject(analysisRefused());
  }

  estimateCost(): Promise<CostResult> {
    return Promise.reject(analysisRefused());
  }

  startMatrix(): Promise<MatrixResult> {
    return Promise.reject(matrixRefused());
  }

  getMatrix(): Promise<MatrixResult> {
    return Promise.reject(matrixRefused());
  }

  cancelMatrix(): Promise<MatrixResult> {
    return Promise.reject(matrixRefused());
  }

  listMatrices(): Promise<MatrixResult[]> {
    return Promise.resolve([]);
  }

  deleteMatrix(): Promise<void> {
    return Promise.reject(matrixRefused());
  }

  compareBenchmarks(aId: string, bId: string): Promise<BenchmarkComparison> {
    try {
      const a = this.find(aId);
      const b = this.find(bId);
      const metrics = BENCHMARK_METRICS.map((metric: BenchmarkMetricKey) => {
        const meanA = a.summaries[metric].mean;
        const meanB = b.summaries[metric].mean;
        const delta = meanA === null || meanB === null ? null : meanB - meanA;
        return {
          metric,
          nA: a.summaries[metric].n,
          nB: b.summaries[metric].n,
          meanA,
          meanB,
          delta,
          deltaPercent: delta === null || !meanA ? null : (delta / meanA) * 100,
        };
      });
      return Promise.resolve({ a: aId, b: bId, metrics, warnings: comparisonWarnings(a, b) });
    } catch (e) {
      return Promise.reject(e);
    }
  }

  deleteBenchmark(): Promise<void> {
    return Promise.reject(benchmarkRefused());
  }

  exportBenchmark(id: string, format: "csv" | "json"): Promise<ExportedFile> {
    try {
      const b = this.find(id);
      if (format === "json") {
        const content = JSON.stringify({ notice: DEMO_DATA_NOTICE, ...b }, null, 2);
        return Promise.resolve({ filename: `benchmark-${id}.json`, mime: "application/json", content });
      }
      const rows = b.observations.map((o) =>
        [b.benchmarkId, o.index, o.outputTokens, o.ttftMs ?? "", o.tpotMs ?? "", o.decodeTps ?? "", o.totalMs].join(","),
      );
      const header = "benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms";
      return Promise.resolve({ filename: `benchmark-${id}.csv`, mime: "text/csv", content: `${[header, ...rows].join("\n")}\n` });
    } catch (e) {
      return Promise.reject(e);
    }
  }

  getSystemResources(): Promise<SystemResources> {
    return Promise.resolve({ ...DEMO_SYSTEM_RESOURCES });
  }

  getObservabilitySummary(): Promise<ObservabilitySummary> {
    return Promise.resolve({ ...DEMO_OBSERVABILITY });
  }

  listFailureEvents(limit: number): Promise<FailureEventPage> {
    const items = [...DEMO_FAILURE_EVENTS].sort((a, b) => b.time.getTime() - a.time.getTime()).slice(0, limit);
    return Promise.resolve({ items, dropped: 0, capacity: 200, source: "demo" });
  }

  private resultsFor(experimentId: string): ExperimentResults {
    const found = DEMO_EXPERIMENT_RESULTS.find((r) => r.experiment.experimentId === experimentId);
    if (!found) throw unknownExperiment();
    return found;
  }

  createExperiment(): Promise<Experiment> {
    return Promise.reject(experimentRefused());
  }

  listExperiments(p: { limit: number; offset: number }): Promise<ExperimentPage> {
    const newestFirst = [...DEMO_EXPERIMENTS].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
    return Promise.resolve({ items: newestFirst.slice(p.offset, p.offset + p.limit), total: newestFirst.length });
  }

  deleteExperiment(): Promise<void> {
    return Promise.reject(experimentRefused());
  }

  startExperimentRun(): Promise<ExperimentRun> {
    return Promise.reject(experimentRefused());
  }

  listExperimentRuns(experimentId: string): Promise<ExperimentRun[]> {
    try {
      return Promise.resolve([this.resultsFor(experimentId).run]);
    } catch (e) {
      return Promise.reject(e);
    }
  }

  listActiveExperimentRuns(): Promise<ExperimentRun[]> {
    return Promise.resolve([]);
  }

  getExperimentRun(runId: string): Promise<ExperimentRun> {
    const found = DEMO_EXPERIMENT_RESULTS.find((r) => r.run.runId === runId);
    return found ? Promise.resolve(found.run) : Promise.reject(unknownRun());
  }

  cancelExperimentRun(): Promise<ExperimentRun> {
    return Promise.reject(experimentRefused());
  }

  getExperimentResults(experimentId: string, runId?: string): Promise<ExperimentResults> {
    try {
      const results = this.resultsFor(experimentId);
      if (runId !== undefined && runId !== results.run.runId) throw unknownRun();
      return Promise.resolve(results);
    } catch (e) {
      return Promise.reject(e);
    }
  }

  exportExperimentReport(): Promise<ExportedFile> {
    return Promise.reject(experimentRefused());
  }

  listEvaluators(): Promise<EvaluatorInfo[]> {
    return Promise.resolve([...DEMO_EVALUATORS]);
  }

  listSampleDatasets(): Promise<SampleDataset[]> {
    return Promise.resolve([...DEMO_SAMPLES]);
  }

  startEvaluationJob(): Promise<EvaluationJob> {
    return Promise.reject(evaluationRefused());
  }

  getEvaluationJob(): Promise<EvaluationJob> {
    return Promise.reject(new ApiError("evaluation_job_not_found", "evaluation job not found", 404));
  }

  listEvaluationJobs(): Promise<EvaluationJob[]> {
    return Promise.resolve([]);
  }

  cancelEvaluationJob(): Promise<EvaluationJob> {
    return Promise.reject(evaluationRefused());
  }

  listEvaluations(p: { limit: number; offset: number }): Promise<EvaluationPage> {
    const newestFirst = [...DEMO_EVALUATIONS].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
    return Promise.resolve({ items: newestFirst.slice(p.offset, p.offset + p.limit), total: newestFirst.length });
  }

  private findEvaluation(id: string): EvaluationRecord {
    const found = DEMO_EVALUATIONS.find((e) => e.evaluationId === id);
    if (!found) throw unknownEvaluation();
    return found;
  }

  getEvaluation(id: string): Promise<EvaluationRecord> {
    try {
      return Promise.resolve(this.findEvaluation(id));
    } catch (e) {
      return Promise.reject(e);
    }
  }

  compareEvaluations(aId: string, bId: string): Promise<EvaluationComparison> {
    try {
      const a = this.findEvaluation(aId).summary;
      const b = this.findEvaluation(bId).summary;
      const pairs: [string, number | null, number | null][] = [
        ["score", a.scoreMean, b.scoreMean],
        ["pass_rate", a.passRate, b.passRate],
        ["ttft_ms", a.ttftMsMean, b.ttftMsMean],
        ["total_ms", a.totalMsMean, b.totalMsMean],
      ];
      const metrics = pairs.map(([metric, meanA, meanB]) => {
        const delta = meanA === null || meanB === null ? null : meanB - meanA;
        return { metric, nA: a.nScored, nB: b.nScored, meanA, meanB, delta, deltaPercent: delta === null || !meanA ? null : (delta / meanA) * 100 };
      });
      return Promise.resolve({ a: aId, b: bId, metrics, warnings: ["demo data: synthetic, not measurements"] });
    } catch (e) {
      return Promise.reject(e);
    }
  }

  exportEvaluation(id: string, format: "json" | "md"): Promise<ExportedFile> {
    try {
      const e = this.findEvaluation(id);
      if (format === "json") {
        return Promise.resolve({ filename: `evaluation-${id}.json`, mime: "application/json", content: JSON.stringify({ notice: DEMO_DATA_NOTICE, ...e }, null, 2) });
      }
      return Promise.resolve({ filename: `evaluation-${id}.md`, mime: "text/markdown", content: `# Demo evaluation ${id}\n\n${DEMO_DATA_NOTICE}\n` });
    } catch (err) {
      return Promise.reject(err);
    }
  }
}
