import type { BenchmarkComparison, BenchmarkJob, BenchmarkPage, BenchmarkRecord, BenchmarkRequest, ExportedFile } from "../../domain/benchmark";
import type { FailureEventPage, ObservabilitySummary } from "../../domain/observability";
import type { MatrixInput, MatrixResult } from "../../domain/matrix";
import type { Baseline, CostResult, RegressionResult } from "../../domain/regression";
import type { EvaluationComparison, EvaluationJob, EvaluationPage, EvaluationRecord, EvaluationRequest, EvaluatorInfo, SampleDataset } from "../../domain/evaluation";
import type { Experiment, ExperimentPage, ExperimentRequest, ExperimentResults, ExperimentRun } from "../../domain/experiment";
import type { GenerateRequest, StreamEvent } from "../../domain/generation";
import type { ModelStatus } from "../../domain/model";
import type { SystemResources } from "../../domain/resources";
import type { RunDetail, RunPage, RunQuery } from "../../domain/run";
import type { TokenizeResult } from "../../domain/tokenize";

/** Everything the UI needs from a backend. Live and demo are two implementations; the UI
 * never mixes them. Failures reject with `ApiError`. */
export interface InferxApi {
  readonly mode: "live" | "demo";
  getModelStatus(): Promise<ModelStatus>;
  loadModel(): Promise<ModelStatus>;
  unloadModel(): Promise<ModelStatus>;
  listRuns(query: RunQuery): Promise<RunPage>;
  getRun(requestId: string): Promise<RunDetail>;
  tokenize(prompt: string, signal?: AbortSignal): Promise<TokenizeResult>;
  /** Streams one generation. Pre-stream failures (409/422/429) throw `ApiError` before any
   * event; later failures arrive as an `error` event. An aborted signal ends it silently. */
  streamGenerate(req: GenerateRequest, signal: AbortSignal): AsyncGenerator<StreamEvent>;
  runBenchmark(req: BenchmarkRequest, signal?: AbortSignal): Promise<BenchmarkRecord>;
  /** Starts a background benchmark (one at a time). Poll with `getBenchmarkJob`. */
  startBenchmarkJob(req: BenchmarkRequest, signal?: AbortSignal): Promise<BenchmarkJob>;
  getBenchmarkJob(id: string): Promise<BenchmarkJob>;
  listBenchmarkJobs(): Promise<BenchmarkJob[]>;
  /** Cooperative: takes effect after the current generation finishes. */
  cancelBenchmarkJob(id: string): Promise<BenchmarkJob>;
  listBenchmarks(p: { limit: number; offset: number }): Promise<BenchmarkPage>;
  getBenchmark(id: string): Promise<BenchmarkRecord>;
  compareBenchmarks(a: string, b: string): Promise<BenchmarkComparison>;
  putBaseline(name: string, benchmarkId: string): Promise<Baseline>;
  listBaselines(): Promise<Baseline[]>;
  deleteBaseline(name: string): Promise<void>;
  checkRegression(baseline: string, candidate: string, tolerancePercent: number): Promise<RegressionResult>;
  estimateCost(benchmarkId: string, hourlyPrice: number, currency: string): Promise<CostResult>;
  startMatrix(input: MatrixInput): Promise<MatrixResult>;
  getMatrix(matrixId: string): Promise<MatrixResult>;
  cancelMatrix(matrixId: string): Promise<MatrixResult>;
  listMatrices(): Promise<MatrixResult[]>;
  deleteMatrix(matrixId: string): Promise<void>;
  deleteBenchmark(id: string): Promise<void>;
  exportBenchmark(id: string, format: "csv" | "json"): Promise<ExportedFile>;
  createExperiment(req: ExperimentRequest): Promise<Experiment>;
  listExperiments(p: { limit: number; offset: number }): Promise<ExperimentPage>;
  deleteExperiment(id: string): Promise<void>;
  /** Starts a background run (one at a time). `prompt` is required for repeat experiments and
   * is verified against the stored hash; it is never kept by the client. */
  startExperimentRun(experimentId: string, prompt: string | null): Promise<ExperimentRun>;
  listExperimentRuns(experimentId: string): Promise<ExperimentRun[]>;
  /** The run executing now, if any, so a reloaded page can re-adopt it. */
  listActiveExperimentRuns(): Promise<ExperimentRun[]>;
  getExperimentRun(runId: string): Promise<ExperimentRun>;
  /** Cooperative: takes effect after the current generation finishes. */
  cancelExperimentRun(runId: string): Promise<ExperimentRun>;
  getExperimentResults(experimentId: string, runId?: string): Promise<ExperimentResults>;
  exportExperimentReport(experimentId: string, format: "md" | "html", runId?: string): Promise<ExportedFile>;
  listEvaluators(): Promise<EvaluatorInfo[]>;
  listSampleDatasets(): Promise<SampleDataset[]>;
  /** Starts a background evaluation (one job of any kind at a time). `req.dataset` is sent once
   * and never kept by the client. Poll with `getEvaluationJob`. */
  startEvaluationJob(req: EvaluationRequest, signal?: AbortSignal): Promise<EvaluationJob>;
  getEvaluationJob(id: string): Promise<EvaluationJob>;
  listEvaluationJobs(): Promise<EvaluationJob[]>;
  /** Cooperative: takes effect before the next item. */
  cancelEvaluationJob(id: string): Promise<EvaluationJob>;
  listEvaluations(p: { limit: number; offset: number }): Promise<EvaluationPage>;
  getEvaluation(id: string): Promise<EvaluationRecord>;
  /** Rejects with `evaluations_not_comparable` (422) unless both are complete, on the same dataset and evaluator version. */
  compareEvaluations(a: string, b: string): Promise<EvaluationComparison>;
  exportEvaluation(id: string, format: "json" | "md"): Promise<ExportedFile>;
  /** Point-in-time machine snapshot. Fetched on demand, never polled. */
  getSystemResources(): Promise<SystemResources>;
  /** Process-local counters, gauges and histograms since server start. Never holds request content. */
  getObservabilitySummary(): Promise<ObservabilitySummary>;
  /** Recent failed requests, newest first (`limit` 1 to 200). */
  listFailureEvents(limit: number): Promise<FailureEventPage>;
}
