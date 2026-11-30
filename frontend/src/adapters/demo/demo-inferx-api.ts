import type { InferxApi } from "../../application/ports/inferx-api";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import type { RunPage, RunQuery } from "../../domain/run";
import { DEMO_RUNS } from "./fixtures";

const STATUS: ModelStatus = {
  loaded: true,
  state: "ready",
  modelId: "demo/sample-model",
  revision: "demo",
  controlEnabled: false,
};

const refused = () => new ApiError("demo_mode", "Model control is unavailable in demo mode.", 0);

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
}
