import type { AccessKeyStore } from "../../application/access-key";
import type { InferxApi } from "../../application/ports/inferx-api";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import type { BenchmarkComparison, BenchmarkJob, BenchmarkPage, BenchmarkRecord, BenchmarkRequest, ExportedFile } from "../../domain/benchmark";
import type { EvaluationComparison, EvaluationJob, EvaluationPage, EvaluationRecord, EvaluationRequest, EvaluatorInfo, SampleDataset } from "../../domain/evaluation";
import type { Experiment, ExperimentPage, ExperimentRequest, ExperimentResults, ExperimentRun } from "../../domain/experiment";
import type { GenerateRequest, StreamEvent } from "../../domain/generation";
import type { RunDetail, RunPage, RunQuery } from "../../domain/run";
import type { FailureEventPage, ObservabilitySummary } from "../../domain/observability";
import type { SystemResources } from "../../domain/resources";
import type { TokenizeResult } from "../../domain/tokenize";
import type { MatrixInput, MatrixResult } from "../../domain/matrix";
import type { Baseline, CostResult, RegressionResult } from "../../domain/regression";
import { type SseMessage, parseSse } from "./sse";
import { toBenchmark, toEvaluation, toEvaluationComparison, toEvaluationJob, toEvaluationJobList, toEvaluationPage, toEvaluators, toSampleDatasets, toExperiment, toExperimentPage, toExperimentResults, toExperimentRun, toExperimentRunList, toGenerationMetrics, toBenchmarkPage, toComparison, toBaseline, toBaselineList, toMatrix, toMatrixList, toCost, toRegression, toJob, toJobList, toModelStatus, toRunDetail, toRunPage, toSystemResources, toTokenizeResult, toFailureEventPage, toObservabilitySummary } from "./mappers";

export function generateBody(req: GenerateRequest): Record<string, unknown> {
  return {
    prompt: req.prompt,
    max_new_tokens: req.maxNewTokens,
    temperature: req.temperature,
    top_k: req.topK,
    top_p: req.topP,
    repetition_penalty: req.repetitionPenalty,
    seed: req.seed,
  };
}

const jsonInit = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
  ...(signal ? { signal } : {}),
});

async function errorFromResponse(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json();
    const error = (body as { error?: { code?: unknown; message?: unknown; request_id?: unknown } }).error;
    if (error && typeof error.code === "string" && typeof error.message === "string") {
      const requestId = typeof error.request_id === "string" ? error.request_id : null;
      return new ApiError(error.code, error.message, res.status, requestId);
    }
  } catch {
    // not JSON (for example an HTML 502 from a proxy)
  }
  return new ApiError("unexpected_response", `unexpected response (HTTP ${res.status})`, res.status);
}

function toStreamEvent(message: SseMessage): StreamEvent | null {
  let data: unknown;
  try {
    data = JSON.parse(message.data);
  } catch {
    return null;
  }
  const d = (typeof data === "object" && data !== null ? data : {}) as Record<string, unknown>;
  if (message.event === "token" && typeof d["index"] === "number" && typeof d["text"] === "string") {
    return { type: "token", index: d["index"], text: d["text"] };
  }
  if (message.event === "done") {
    return {
      type: "done",
      requestId: typeof d["request_id"] === "string" ? d["request_id"] : "",
      finishReason: typeof d["finish_reason"] === "string" ? d["finish_reason"] : null,
      promptTokens: typeof d["prompt_tokens"] === "number" ? d["prompt_tokens"] : 0,
      outputTokens: typeof d["output_tokens"] === "number" ? d["output_tokens"] : 0,
      metrics: toGenerationMetrics(d["metrics"]),
    };
  }
  if (message.event === "error") {
    const e = (typeof d["error"] === "object" && d["error"] !== null ? d["error"] : {}) as Record<string, unknown>;
    return {
      type: "error",
      code: typeof e["code"] === "string" ? e["code"] : "unknown_error",
      message: typeof e["message"] === "string" ? e["message"] : "the generation failed",
      requestId: typeof e["request_id"] === "string" ? e["request_id"] : null,
    };
  }
  return null;
}

export class HttpInferxApi implements InferxApi {
  readonly mode = "live" as const;

  constructor(
    private readonly baseUrl: string,
    private readonly fetchFn: typeof fetch = (...args) => fetch(...args),
    private readonly accessKey?: AccessKeyStore,
  ) {}

  private async fetchOk(path: string, init?: RequestInit): Promise<Response> {
    const key = this.accessKey?.key() ?? null;
    const sent = key === null ? init : { ...init, headers: { ...(init?.headers as Record<string, string> | undefined), Authorization: `Bearer ${key}` } };
    let res: Response;
    try {
      res = await this.fetchFn(`${this.baseUrl}${path}`, sent);
    } catch (err) {
      if (init?.signal?.aborted) throw err;
      throw new ApiError("network_error", "could not reach the backend", 0);
    }
    if (!res.ok) {
      const error = await errorFromResponse(res);
      // "unauthorized" means the API key; a worker's token has its own code.
      if (error.code === "unauthorized") this.accessKey?.refuse(key);
      throw error;
    }
    return res;
  }

  private async request(path: string, init?: RequestInit): Promise<unknown> {
    const res = await this.fetchOk(path, init);
    try {
      return await res.json();
    } catch {
      throw new ApiError("unexpected_response", "the backend returned a non-JSON response", res.status);
    }
  }

  async getModelStatus(): Promise<ModelStatus> {
    return toModelStatus(await this.request("/v1/model"));
  }

  async loadModel(): Promise<ModelStatus> {
    return toModelStatus(await this.request("/v1/model/load", { method: "POST" }));
  }

  async unloadModel(): Promise<ModelStatus> {
    return toModelStatus(await this.request("/v1/model/unload", { method: "POST" }));
  }

  async listRuns(query: RunQuery): Promise<RunPage> {
    const params = new URLSearchParams({ limit: String(query.limit), offset: String(query.offset) });
    if (query.status) params.set("status", query.status);
    return toRunPage(await this.request(`/v1/runs?${params.toString()}`));
  }

  async getRun(requestId: string): Promise<RunDetail> {
    return toRunDetail(await this.request(`/v1/runs/${encodeURIComponent(requestId)}`));
  }

  async tokenize(prompt: string, signal?: AbortSignal): Promise<TokenizeResult> {
    return toTokenizeResult(await this.request("/v1/tokenize", jsonInit({ prompt }, signal)));
  }

  async runBenchmark(req: BenchmarkRequest, signal?: AbortSignal): Promise<BenchmarkRecord> {
    const body = { ...generateBody(req), warmup_runs: req.warmupRuns, measured_runs: req.measuredRuns, label: req.label };
    return toBenchmark(await this.request("/v1/benchmarks", jsonInit(body, signal)));
  }

  async startBenchmarkJob(req: BenchmarkRequest, signal?: AbortSignal): Promise<BenchmarkJob> {
    const body = { ...generateBody(req), warmup_runs: req.warmupRuns, measured_runs: req.measuredRuns, label: req.label };
    return toJob(await this.request("/v1/benchmarks/jobs", jsonInit(body, signal)));
  }

  async getBenchmarkJob(id: string): Promise<BenchmarkJob> {
    return toJob(await this.request(`/v1/benchmarks/jobs/${encodeURIComponent(id)}`));
  }

  async listBenchmarkJobs(): Promise<BenchmarkJob[]> {
    return toJobList(await this.request("/v1/benchmarks/jobs"));
  }

  async cancelBenchmarkJob(id: string): Promise<BenchmarkJob> {
    return toJob(await this.request(`/v1/benchmarks/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }));
  }

  async listBenchmarks(p: { limit: number; offset: number }): Promise<BenchmarkPage> {
    const params = new URLSearchParams({ limit: String(p.limit), offset: String(p.offset) });
    return toBenchmarkPage(await this.request(`/v1/benchmarks?${params.toString()}`));
  }

  async getBenchmark(id: string): Promise<BenchmarkRecord> {
    return toBenchmark(await this.request(`/v1/benchmarks/${encodeURIComponent(id)}`));
  }

  async compareBenchmarks(a: string, b: string): Promise<BenchmarkComparison> {
    const params = new URLSearchParams({ a, b });
    return toComparison(await this.request(`/v1/benchmarks/compare?${params.toString()}`));
  }

  async putBaseline(name: string, benchmarkId: string): Promise<Baseline> {
    const init = { ...jsonInit({ benchmark_id: benchmarkId }), method: "PUT" };
    return toBaseline(await this.request(`/v1/benchmarks/baselines/${encodeURIComponent(name)}`, init));
  }

  async listBaselines(): Promise<Baseline[]> {
    return toBaselineList(await this.request("/v1/benchmarks/baselines"));
  }

  async deleteBaseline(name: string): Promise<void> {
    await this.fetchOk(`/v1/benchmarks/baselines/${encodeURIComponent(name)}`, { method: "DELETE" });
  }

  async checkRegression(baseline: string, candidate: string, tolerancePercent: number): Promise<RegressionResult> {
    const params = new URLSearchParams({ baseline, candidate, tolerance_percent: String(tolerancePercent) });
    return toRegression(await this.request(`/v1/benchmarks/regression?${params.toString()}`));
  }

  async estimateCost(benchmarkId: string, hourlyPrice: number, currency: string): Promise<CostResult> {
    const params = new URLSearchParams({ benchmark_id: benchmarkId, hourly_price: String(hourlyPrice), currency });
    return toCost(await this.request(`/v1/benchmarks/cost?${params.toString()}`));
  }

  async startMatrix(input: MatrixInput): Promise<MatrixResult> {
    const body = { prompt: input.prompt, max_new_tokens: input.maxNewTokens, warmup_runs: input.warmupRuns, measured_runs: input.measuredRuns, precisions: input.precisions };
    return toMatrix(await this.request("/v1/benchmarks/matrix", jsonInit(body)));
  }

  async getMatrix(matrixId: string): Promise<MatrixResult> {
    return toMatrix(await this.request(`/v1/benchmarks/matrix/${encodeURIComponent(matrixId)}`));
  }

  async cancelMatrix(matrixId: string): Promise<MatrixResult> {
    return toMatrix(await this.request(`/v1/benchmarks/matrix/${encodeURIComponent(matrixId)}/cancel`, { method: "POST" }));
  }

  async listMatrices(): Promise<MatrixResult[]> {
    return toMatrixList(await this.request("/v1/benchmarks/matrix"));
  }

  async deleteMatrix(matrixId: string): Promise<void> {
    await this.fetchOk(`/v1/benchmarks/matrix/${encodeURIComponent(matrixId)}`, { method: "DELETE" });
  }

  async deleteBenchmark(id: string): Promise<void> {
    await this.fetchOk(`/v1/benchmarks/${encodeURIComponent(id)}`, { method: "DELETE" });
  }

  async *streamGenerate(req: GenerateRequest, signal: AbortSignal): AsyncGenerator<StreamEvent> {
    const init: RequestInit = {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(generateBody(req)),
      signal,
    };
    let res: Response;
    try {
      res = await this.fetchOk("/v1/generate/stream", init);
    } catch (err) {
      if (signal.aborted) return;
      throw err;
    }
    if (!res.body) {
      yield { type: "error", code: "stream_ended_unexpectedly", message: "the stream ended unexpectedly", requestId: null };
      return;
    }
    try {
      for await (const message of parseSse(res.body)) {
        if (signal.aborted) return;
        const event = toStreamEvent(message);
        if (!event) continue;
        yield event;
        if (event.type !== "token") return;
      }
    } catch {
      if (signal.aborted) return;
      yield { type: "error", code: "network_error", message: "the connection was lost during streaming", requestId: null };
      return;
    }
    if (signal.aborted) return;
    yield { type: "error", code: "stream_ended_unexpectedly", message: "the stream ended unexpectedly", requestId: null };
  }

  async exportBenchmark(id: string, format: "csv" | "json"): Promise<ExportedFile> {
    const res = await this.fetchOk(`/v1/benchmarks/${encodeURIComponent(id)}/export?format=${format}`);
    if (format === "json") {
      return { filename: `benchmark-${id}.json`, mime: "application/json", content: JSON.stringify(await res.json(), null, 2) };
    }
    const disposition = res.headers.get("Content-Disposition") ?? "";
    const named = /filename="([^"\\/]+)"/.exec(disposition)?.[1];
    return { filename: named ?? `benchmark-${id}.csv`, mime: "text/csv", content: await res.text() };
  }

  async listEvaluators(): Promise<EvaluatorInfo[]> {
    return toEvaluators(await this.request("/v1/evaluators"));
  }

  async listSampleDatasets(): Promise<SampleDataset[]> {
    return toSampleDatasets(await this.request("/v1/evaluations/samples"));
  }

  async startEvaluationJob(req: EvaluationRequest, signal?: AbortSignal): Promise<EvaluationJob> {
    const body = {
      dataset: req.dataset,
      sample_dataset: req.sampleDataset,
      provenance: req.provenance,
      evaluator: req.evaluator,
      label: req.label,
      max_new_tokens: req.maxNewTokens,
      temperature: req.temperature,
      top_k: req.topK,
      top_p: req.topP,
      repetition_penalty: req.repetitionPenalty,
      seed: req.seed,
    };
    return toEvaluationJob(await this.request("/v1/evaluations/jobs", jsonInit(body, signal)));
  }

  async getEvaluationJob(id: string): Promise<EvaluationJob> {
    return toEvaluationJob(await this.request(`/v1/evaluations/jobs/${encodeURIComponent(id)}`));
  }

  async listEvaluationJobs(): Promise<EvaluationJob[]> {
    return toEvaluationJobList(await this.request("/v1/evaluations/jobs"));
  }

  async cancelEvaluationJob(id: string): Promise<EvaluationJob> {
    return toEvaluationJob(await this.request(`/v1/evaluations/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }));
  }

  async listEvaluations(p: { limit: number; offset: number }): Promise<EvaluationPage> {
    const params = new URLSearchParams({ limit: String(p.limit), offset: String(p.offset) });
    return toEvaluationPage(await this.request(`/v1/evaluations?${params.toString()}`));
  }

  async getEvaluation(id: string): Promise<EvaluationRecord> {
    return toEvaluation(await this.request(`/v1/evaluations/${encodeURIComponent(id)}`));
  }

  async compareEvaluations(a: string, b: string): Promise<EvaluationComparison> {
    const params = new URLSearchParams({ a, b });
    return toEvaluationComparison(await this.request(`/v1/evaluations/compare?${params.toString()}`));
  }

  async exportEvaluation(id: string, format: "json" | "md"): Promise<ExportedFile> {
    const res = await this.fetchOk(`/v1/evaluations/${encodeURIComponent(id)}/export?format=${format}`);
    if (format === "json") {
      return { filename: `evaluation-${id}.json`, mime: "application/json", content: JSON.stringify(await res.json(), null, 2) };
    }
    const disposition = res.headers.get("Content-Disposition") ?? "";
    const named = /filename="([^"\\/]+)"/.exec(disposition)?.[1];
    return { filename: named ?? `evaluation-${id}.md`, mime: "text/markdown", content: await res.text() };
  }

  async createExperiment(req: ExperimentRequest): Promise<Experiment> {
    const body: Record<string, unknown> = { name: req.name, question: req.question, kind: req.kind, warmup_runs: req.warmupRuns, measured_runs: req.measuredRuns };
    if (req.kind === "repeat") body["prompt"] = req.prompt;
    else body["sweep_targets"] = req.sweepTargets;
    if (req.maxNewTokens !== null) body["max_new_tokens"] = req.maxNewTokens;
    return toExperiment(await this.request("/v1/experiments", jsonInit(body)));
  }

  async listExperiments(p: { limit: number; offset: number }): Promise<ExperimentPage> {
    const params = new URLSearchParams({ limit: String(p.limit), offset: String(p.offset) });
    return toExperimentPage(await this.request(`/v1/experiments?${params.toString()}`));
  }

  async deleteExperiment(id: string): Promise<void> {
    await this.fetchOk(`/v1/experiments/${encodeURIComponent(id)}`, { method: "DELETE" });
  }

  async startExperimentRun(experimentId: string, prompt: string | null): Promise<ExperimentRun> {
    const body = prompt === null ? {} : { prompt };
    return toExperimentRun(await this.request(`/v1/experiments/${encodeURIComponent(experimentId)}/runs`, jsonInit(body)));
  }

  async listExperimentRuns(experimentId: string): Promise<ExperimentRun[]> {
    return toExperimentRunList(await this.request(`/v1/experiments/${encodeURIComponent(experimentId)}/runs`));
  }

  async listActiveExperimentRuns(): Promise<ExperimentRun[]> {
    return toExperimentRunList(await this.request("/v1/experiment-runs?status=running"));
  }

  async getExperimentRun(runId: string): Promise<ExperimentRun> {
    return toExperimentRun(await this.request(`/v1/experiment-runs/${encodeURIComponent(runId)}`));
  }

  async cancelExperimentRun(runId: string): Promise<ExperimentRun> {
    return toExperimentRun(await this.request(`/v1/experiment-runs/${encodeURIComponent(runId)}/cancel`, { method: "POST" }));
  }

  async getExperimentResults(experimentId: string, runId?: string): Promise<ExperimentResults> {
    const query = runId ? `?${new URLSearchParams({ run_id: runId }).toString()}` : "";
    return toExperimentResults(await this.request(`/v1/experiments/${encodeURIComponent(experimentId)}/results${query}`));
  }

  async exportExperimentReport(experimentId: string, format: "md" | "html", runId?: string): Promise<ExportedFile> {
    const params = new URLSearchParams({ format });
    if (runId) params.set("run_id", runId);
    const res = await this.fetchOk(`/v1/experiments/${encodeURIComponent(experimentId)}/report?${params.toString()}`);
    const named = /filename="([^"\\/]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
    return {
      filename: named ?? `experiment-${experimentId}.${format}`,
      mime: format === "md" ? "text/markdown" : "text/html",
      content: await res.text(),
    };
  }

  async getSystemResources(): Promise<SystemResources> {
    return toSystemResources(await this.request("/v1/system/resources"));
  }

  async getObservabilitySummary(): Promise<ObservabilitySummary> {
    return toObservabilitySummary(await this.request("/v1/observability/summary"));
  }

  async listFailureEvents(limit: number): Promise<FailureEventPage> {
    return toFailureEventPage(await this.request(`/v1/observability/events?${new URLSearchParams({ limit: String(limit) }).toString()}`));
  }
}
