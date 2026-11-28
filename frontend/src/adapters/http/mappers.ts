import { ApiError } from "../../domain/api-error";
import { type ModelStatus, toModelState } from "../../domain/model";
import type { Metric } from "../../domain/provenance";
import type { RunKind, RunPage, RunStatus, RunSummary } from "../../domain/run";
import type { Json } from "./dto";

const bad = (what: string) => new ApiError("unexpected_response", `unexpected ${what} from the API`, 200);

function asRecord(value: unknown, what: string): Json {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw bad(what);
  return value as Json;
}

const str = (v: unknown, what: string): string => {
  if (typeof v !== "string") throw bad(what);
  return v;
};

const numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strOrNull = (v: unknown): string | null => (typeof v === "string" ? v : null);
const measured = (v: unknown): Metric => ({ value: numOrNull(v), provenance: "measured" });

export function toModelStatus(data: unknown): ModelStatus {
  const d = asRecord(data, "model status");
  if (typeof d["loaded"] !== "boolean") throw bad("model status");
  return {
    loaded: d["loaded"],
    state: toModelState(d["state"]),
    modelId: str(d["model_id"], "model status"),
    revision: str(d["revision"], "model status"),
    controlEnabled: d["control_enabled"] === true,
  };
}

const KINDS: readonly RunKind[] = ["generate", "stream"];
const STATUSES: readonly RunStatus[] = ["completed", "failed", "cancelled"];

function toRun(data: unknown): RunSummary {
  const d = asRecord(data, "run");
  const createdAt = new Date(str(d["created_at"], "run"));
  const env = typeof d["environment"] === "object" && d["environment"] !== null ? (d["environment"] as Json) : {};
  return {
    requestId: str(d["request_id"], "run"),
    createdAt,
    kind: KINDS.find((k) => k === d["kind"]) ?? "unknown",
    status: STATUSES.find((s) => s === d["status"]) ?? "unknown",
    finishReason: strOrNull(d["finish_reason"]),
    promptTokens: numOrNull(d["prompt_tokens"]),
    outputTokens: numOrNull(d["output_tokens"]),
    ttft: measured(d["ttft_ms"]),
    tpot: measured(d["tpot_ms"]),
    decodeTps: measured(d["decode_tps"]),
    total: measured(d["total_ms"]),
    environment: Object.fromEntries(Object.entries(env).map(([k, v]) => [k, String(v)])),
    source: "live",
  };
}

export function toRunPage(data: unknown): RunPage {
  const d = asRecord(data, "run list");
  if (!Array.isArray(d["items"]) || typeof d["total"] !== "number") throw bad("run list");
  return { items: d["items"].map(toRun), total: d["total"] };
}
