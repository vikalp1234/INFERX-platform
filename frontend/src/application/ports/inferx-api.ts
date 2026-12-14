import type { BenchmarkComparison, BenchmarkJob, BenchmarkPage, BenchmarkRecord, BenchmarkRequest, ExportedFile } from "../../domain/benchmark";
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
  deleteBenchmark(id: string): Promise<void>;
  exportBenchmark(id: string, format: "csv" | "json"): Promise<ExportedFile>;
  /** Point-in-time machine snapshot. Fetched on demand, never polled. */
  getSystemResources(): Promise<SystemResources>;
}
