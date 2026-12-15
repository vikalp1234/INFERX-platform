import type { InferxApi } from "../../application/ports/inferx-api";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DemoInferxApi } from "./demo-inferx-api";
import { DEMO_KV_BYTES_PER_TOKEN } from "./fixtures";

const api: InferxApi = new DemoInferxApi();

afterEach(() => vi.restoreAllMocks());

describe("demo experiments", () => {
  it("lists a sweep and a repeat, newest first, all demo", async () => {
    const { items, total } = await api.listExperiments({ limit: 10, offset: 0 });
    expect(total).toBe(2);
    expect(items.map((e) => e.name).sort()).toEqual(["demo-context-sweep", "demo-repeat"]);
    expect(items.every((e) => e.source === "demo")).toBe(true);
    const times = items.map((e) => e.createdAt.getTime());
    expect(times).toEqual([...times].sort((a, b) => b - a));
    expect((await api.listExperiments({ limit: 1, offset: 1 })).items).toHaveLength(1);
  });

  it("serves a 5-point sweep with ordered points, p95 present and p99 insufficient", async () => {
    const sweep = (await api.listExperiments({ limit: 10, offset: 0 })).items.find((e) => e.kind === "context_sweep")!;
    expect(sweep.sweepTargets).toEqual([16, 64, 128, 256, 512]);
    const r = await api.getExperimentResults(sweep.experimentId);
    expect(r.points.map((p) => p.pointIndex)).toEqual([0, 1, 2, 3, 4]);
    expect(r.points.map((p) => p.targetPromptTokens)).toEqual([16, 64, 128, 256, 512]);
    for (const p of r.points) {
      expect(p.benchmark.source).toBe("demo");
      const ttft = p.benchmark.summaries.ttft_ms.percentiles;
      expect(ttft.p95.value).not.toBeNull();
      expect(ttft.p99).toMatchObject({ value: null, n: 20, reason: "insufficient_samples" });
      expect(p.kvCacheEstimateBytes).toBe(DEMO_KV_BYTES_PER_TOKEN * p.benchmark.promptTokens);
    }
    expect(r.points.some((p) => p.earlyStopRuns > 0)).toBe(true);
    expect(r.warnings.length).toBeGreaterThan(0);
    expect(r.warnings.every((w) => w.startsWith("DEMO DATA"))).toBe(true);
    expect(r.run.status).toBe("completed");
    expect(r.experiment.source).toBe("demo");
  });

  it("serves a 100-run repeat with all three percentiles", async () => {
    const rep = (await api.listExperiments({ limit: 10, offset: 0 })).items.find((e) => e.kind === "repeat")!;
    const r = await api.getExperimentResults(rep.experimentId);
    expect(r.points).toHaveLength(1);
    const p = r.points[0]!.benchmark.summaries.ttft_ms.percentiles;
    expect(p.p50.value).not.toBeNull();
    expect(p.p95.value).not.toBeNull();
    expect(p.p99).toMatchObject({ n: 100, reason: null });
    expect(p.p99.value).not.toBeNull();
    expect(rep.promptSha256).toBe("de".repeat(32));
  });

  it("serves runs and rejects unknown ids with the right codes", async () => {
    const e = (await api.listExperiments({ limit: 10, offset: 0 })).items[0]!;
    const runs = await api.listExperimentRuns(e.experimentId);
    expect(runs).toHaveLength(1);
    expect((await api.getExperimentRun(runs[0]!.runId)).experimentId).toBe(e.experimentId);
    expect(await api.listActiveExperimentRuns()).toEqual([]);
    await expect(api.getExperimentResults("nope")).rejects.toMatchObject({ code: "experiment_not_found" });
    await expect(api.getExperimentResults(e.experimentId, "nope")).rejects.toMatchObject({ code: "experiment_run_not_found" });
    await expect(api.listExperimentRuns("nope")).rejects.toMatchObject({ code: "experiment_not_found" });
    await expect(api.getExperimentRun("nope")).rejects.toMatchObject({ code: "experiment_run_not_found" });
  });

  it("refuses every mutating call with demo_mode and never uses the network", async () => {
    const spy = vi.spyOn(globalThis, "fetch");
    const req = { name: "x", question: "q", kind: "repeat" as const, prompt: "p", sweepTargets: null, warmupRuns: 0, measuredRuns: 1, maxNewTokens: null };
    const calls = [
      () => api.createExperiment(req),
      () => api.startExperimentRun("e", null),
      () => api.cancelExperimentRun("r"),
      () => api.deleteExperiment("e"),
      () => api.exportExperimentReport("e", "md"),
    ];
    for (const call of calls) await expect(call()).rejects.toMatchObject({ code: "demo_mode" });
    expect(spy).not.toHaveBeenCalled();
  });
});
