import { vi } from "vitest";
import type { InferxApi } from "../application/ports/inferx-api";
import type { ModelStatus } from "../domain/model";

export const READY: ModelStatus = {
  loaded: true,
  state: "ready",
  modelId: "test/model",
  revision: "rev-1",
  controlEnabled: true,
};

export function makeApi(overrides: Partial<InferxApi> = {}): InferxApi {
  return {
    mode: "live",
    getModelStatus: vi.fn(() => Promise.resolve(READY)),
    loadModel: vi.fn(() => Promise.resolve(READY)),
    unloadModel: vi.fn(() => Promise.resolve({ ...READY, loaded: false, state: "unloaded" as const })),
    listRuns: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
    ...overrides,
  };
}
