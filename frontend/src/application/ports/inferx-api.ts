import type { ModelStatus } from "../../domain/model";
import type { RunPage, RunQuery } from "../../domain/run";

/** Everything the UI needs from a backend. Live and demo are two implementations; the UI
 * never mixes them. Failures reject with `ApiError`. */
export interface InferxApi {
  readonly mode: "live" | "demo";
  getModelStatus(): Promise<ModelStatus>;
  loadModel(): Promise<ModelStatus>;
  unloadModel(): Promise<ModelStatus>;
  listRuns(query: RunQuery): Promise<RunPage>;
}
