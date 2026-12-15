import type { EngineInfo } from "./engine";

export const MODEL_STATES = ["unloaded", "loading", "ready", "busy", "unloading", "error"] as const;
export type ModelState = (typeof MODEL_STATES)[number];

export interface ModelStatus {
  loaded: boolean;
  /** Future backend states that this build does not know map to "unknown". */
  state: ModelState | "unknown";
  modelId: string;
  revision: string;
  controlEnabled: boolean;
  /** Null when the server (an older version) does not report an engine. */
  engine: EngineInfo | null;
}

export function toModelState(value: unknown): ModelStatus["state"] {
  return MODEL_STATES.find((s) => s === value) ?? "unknown";
}
