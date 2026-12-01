import type { Metric } from "./provenance";

export type RunKind = "generate" | "stream" | "unknown";
export type RunStatus = "completed" | "failed" | "cancelled" | "unknown";

export interface RunSummary {
  requestId: string;
  createdAt: Date;
  kind: RunKind;
  status: RunStatus;
  finishReason: string | null;
  promptTokens: number | null;
  outputTokens: number | null;
  ttft: Metric;
  tpot: Metric;
  decodeTps: Metric;
  total: Metric;
  environment: Record<string, string>;
  source: "live" | "demo";
}

export interface RunPage {
  items: RunSummary[];
  total: number;
}

export interface RunQuery {
  limit: number;
  offset: number;
  status?: Exclude<RunStatus, "unknown">;
}

export interface RunDetail extends RunSummary {
  tokenOffsetsNs: number[];
  config: Record<string, unknown>;
}
