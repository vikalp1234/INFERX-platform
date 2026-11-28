/**
 * DEMO FIXTURES. Every value in this file is INVENTED for illustration. None of it was
 * produced by a model, a benchmark or any hardware. It exists so the UI can be shown and
 * tested without a backend, and it is always displayed with a demo label.
 */
import type { Metric } from "../../domain/provenance";
import type { RunSummary } from "../../domain/run";

export const DEMO_DATA_NOTICE = "Synthetic sample data for illustration; not measurements.";

const demo = (value: number | null): Metric => ({ value, provenance: "demo" });
const T0 = Date.UTC(2026, 10, 1, 9, 0, 0);

function run(i: number, overrides: Partial<RunSummary> = {}): RunSummary {
  const tokens = 16 + (i % 4) * 8;
  return {
    requestId: `demo-run-${String(i).padStart(2, "0")}`,
    createdAt: new Date(T0 + i * 3_600_000),
    kind: i % 2 === 0 ? "generate" : "stream",
    status: "completed",
    finishReason: "length",
    promptTokens: 8 + (i % 3),
    outputTokens: tokens,
    ttft: demo(60 + (i % 5) * 4),
    tpot: demo(24 + (i % 3)),
    decodeTps: demo(36 + (i % 4)),
    total: demo(400 + tokens * 25),
    environment: { device: "demo", note: "synthetic" },
    source: "demo",
    ...overrides,
  };
}

const none = demo(null);

/** Oldest to newest by construction; the adapter sorts newest first. */
export const DEMO_RUNS: RunSummary[] = [
  run(0),
  run(1),
  run(2),
  run(3, { outputTokens: 1, finishReason: "stop", tpot: none, decodeTps: none, total: demo(95) }),
  run(4),
  run(5, { status: "failed", finishReason: null, outputTokens: null, promptTokens: 9, ttft: none, tpot: none, decodeTps: none, total: none }),
  run(6),
  run(7),
  run(8, { status: "cancelled", finishReason: "cancelled", outputTokens: 5 }),
  run(9),
  run(10),
  run(11),
];
