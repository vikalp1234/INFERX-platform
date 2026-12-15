import { describe, expect, it } from "vitest";
import { ApiError } from "../../domain/api-error";
import { DemoInferxApi } from "./demo-inferx-api";
import { DEMO_DATA_NOTICE, DEMO_RUNS } from "./fixtures";

const api = new DemoInferxApi();
const metrics = (r: (typeof DEMO_RUNS)[number]) => [r.ttft, r.tpot, r.decodeTps, r.total];

describe("DemoInferxApi", () => {
  it("is labelled demo with a ready, uncontrollable model", async () => {
    expect(api.mode).toBe("demo");
    const status = await api.getModelStatus();
    expect(status).toMatchObject({ loaded: true, state: "ready", controlEnabled: false });
  });

  it("reports a fixed demo engine with the same capability names as a live one", async () => {
    const engine = (await api.getModelStatus()).engine;
    expect(engine?.name).toBe("demo");
    expect(Object.keys(engine?.capabilities ?? {})).toEqual(["streaming", "cancellation", "seed", "top_k", "top_p", "repetition_penalty", "token_timings", "kv_cache_estimate", "batching", "quantization"]);
    expect(engine?.capabilities.batching).toBe(false);
  });

  it("marks every run and every metric as demo", async () => {
    const { items, total } = await api.listRuns({ limit: 100, offset: 0 });
    expect(total).toBe(12);
    expect(items).toHaveLength(12);
    for (const run of items) {
      expect(run.source).toBe("demo");
      for (const metric of metrics(run)) expect(metric.provenance).toBe("demo");
    }
  });

  it("pages newest first and filters by status", async () => {
    const all = (await api.listRuns({ limit: 100, offset: 0 })).items;
    const times = all.map((r) => r.createdAt.getTime());
    expect(times).toEqual([...times].sort((a, b) => b - a));
    const page = await api.listRuns({ limit: 5, offset: 10 });
    expect(page.items).toHaveLength(2);
    expect(page.total).toBe(12);
    const failed = await api.listRuns({ limit: 100, offset: 0, status: "failed" });
    expect(failed.items.length).toBeGreaterThan(0);
    expect(failed.items.every((r) => r.status === "failed")).toBe(true);
    expect(failed.total).toBe(failed.items.length);
  });

  it("includes the failed, cancelled and single-token edge cases", async () => {
    const { items } = await api.listRuns({ limit: 100, offset: 0 });
    expect(items.some((r) => r.status === "failed")).toBe(true);
    expect(items.some((r) => r.status === "cancelled")).toBe(true);
    const single = items.find((r) => r.outputTokens === 1);
    expect(single?.tpot.value).toBeNull();
    expect(single?.decodeTps.value).toBeNull();
    expect(single?.ttft.value).not.toBeNull();
  });

  it("rejects load and unload with demo_mode", async () => {
    for (const call of [() => api.loadModel(), () => api.unloadModel()]) {
      const error = await call().catch((e: unknown) => e);
      expect(error).toBeInstanceOf(ApiError);
      expect(error).toMatchObject({ code: "demo_mode" });
    }
  });

  it("is deterministic and never contains the word measured", async () => {
    const a = JSON.stringify(await api.listRuns({ limit: 100, offset: 0 }));
    const b = JSON.stringify(await new DemoInferxApi().listRuns({ limit: 100, offset: 0 }));
    expect(a).toBe(b);
    expect(a.toLowerCase()).not.toContain("measured");
    expect(DEMO_DATA_NOTICE).toBe("Synthetic sample data for illustration; not measurements.");
  });
});
