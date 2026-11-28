import type { InferxApi } from "../../application/ports/inferx-api";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import type { RunPage, RunQuery } from "../../domain/run";
import { toModelStatus, toRunPage } from "./mappers";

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

  private async request(path: string, init?: RequestInit): Promise<unknown> {
    let res: Response;
    try {
      res = await this.fetchFn(`${this.baseUrl}${path}`, init);
    } catch {
      throw new ApiError("network_error", "could not reach the backend", 0);
    }
    if (!res.ok) throw await errorFromResponse(res);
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
}
