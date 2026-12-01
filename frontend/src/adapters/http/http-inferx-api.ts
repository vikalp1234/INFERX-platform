import type { InferxApi } from "../../application/ports/inferx-api";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import type { BenchmarkComparison, BenchmarkPage, BenchmarkRecord, BenchmarkRequest, ExportedFile } from "../../domain/benchmark";
import type { GenerateRequest } from "../../domain/generation";
import type { RunDetail, RunPage, RunQuery } from "../../domain/run";
import type { TokenizeResult } from "../../domain/tokenize";
import { toBenchmark, toBenchmarkPage, toComparison, toModelStatus, toRunDetail, toRunPage, toTokenizeResult } from "./mappers";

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

export class HttpInferxApi implements InferxApi {
  readonly mode = "live" as const;

  constructor(
    private readonly baseUrl: string,
    private readonly fetchFn: typeof fetch = (...args) => fetch(...args),
  ) {}

  private async fetchOk(path: string, init?: RequestInit): Promise<Response> {
    let res: Response;
    try {
      res = await this.fetchFn(`${this.baseUrl}${path}`, init);
    } catch (err) {
      if (init?.signal?.aborted) throw err;
      throw new ApiError("network_error", "could not reach the backend", 0);
    }
    if (!res.ok) throw await errorFromResponse(res);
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

  async deleteBenchmark(id: string): Promise<void> {
    await this.fetchOk(`/v1/benchmarks/${encodeURIComponent(id)}`, { method: "DELETE" });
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
}
