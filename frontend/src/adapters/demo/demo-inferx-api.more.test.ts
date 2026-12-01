import type { InferxApi } from "../../application/ports/inferx-api";
import { describe, expect, it } from "vitest";
import { DemoInferxApi } from "./demo-inferx-api";
import { DEMO_RUNS } from "./fixtures";

const api: InferxApi = new DemoInferxApi();
const req = { prompt: "x", maxNewTokens: 4, temperature: 0, topK: null, topP: null, repetitionPenalty: 1, seed: null, warmupRuns: 1, measuredRuns: 3, label: null };

describe("demo tokenize and run detail", () => {
  it("tokenizes deterministically by whitespace with ids from the index", async () => {
    expect(await api.tokenize("a bb  ccc")).toEqual({
      tokenCount: 3,
      tokens: [
        { id: 0, text: "a" },
        { id: 1, text: "bb" },
        { id: 2, text: "ccc" },
      ],
    });
    expect(await api.tokenize("")).toEqual({ tokenCount: 0, tokens: [] });
  });
  it("returns offsets for every demo run, one for a one-token run, none for a failed run", async () => {
    for (const r of DEMO_RUNS) {
      const d = await api.getRun(r.requestId);
      expect(d.source).toBe("demo");
      expect(d.tokenOffsetsNs).toHaveLength(r.outputTokens ?? 0);
      expect([...d.tokenOffsetsNs]).toEqual([...d.tokenOffsetsNs].sort((a, b) => a - b));
    }
    await expect(api.getRun("nope")).rejects.toMatchObject({ code: "run_not_found" });
  });
});

describe("demo benchmarks", () => {
  it("has three records incl. one failed, all demo", async () => {
    const { items, total } = await api.listBenchmarks({ limit: 10, offset: 0 });
    expect(total).toBe(3);
    expect(items.every((b) => b.source === "demo")).toBe(true);
    expect(items.filter((b) => b.status === "failed")).toHaveLength(1);
    const times = items.map((b) => b.createdAt.getTime());
    expect(times).toEqual([...times].sort((a, b) => b - a));
  });
  it("summaries match the observations", async () => {
    const b = await api.getBenchmark("demo-bench-1");
    const v = b.observations.map((o) => o.ttftMs ?? 0);
    expect(b.summaries.ttft_ms.n).toBe(3);
    expect(b.summaries.ttft_ms.mean).toBeCloseTo(v.reduce((x, y) => x + y, 0) / 3, 6);
    await expect(api.getBenchmark("missing")).rejects.toMatchObject({ code: "benchmark_not_found" });
  });
  it("compares comparable records without warnings and flags differences", async () => {
    const clean = await api.compareBenchmarks("demo-bench-1", "demo-bench-2");
    expect(clean.warnings).toEqual([]);
    expect(clean.metrics.map((m) => m.metric)).toEqual(["ttft_ms", "tpot_ms", "decode_tps", "total_ms"]);
    const m = clean.metrics[0]!;
    expect(m.delta).toBeCloseTo((m.meanB ?? 0) - (m.meanA ?? 0), 6);
    const odd = await api.compareBenchmarks("demo-bench-1", "demo-bench-3");
    expect(odd.warnings).toEqual(expect.arrayContaining(["generation config differs", "benchmark B failed part-way; its observations are incomplete"]));
  });
  it("refuses to run or delete in demo mode and exports labelled client-side files", async () => {
    await expect(api.runBenchmark(req)).rejects.toMatchObject({ code: "demo_mode" });
    await expect(api.deleteBenchmark("demo-bench-1")).rejects.toMatchObject({ code: "demo_mode" });
    const csv = await api.exportBenchmark("demo-bench-1", "csv");
    expect(csv.filename).toContain("demo");
    expect(csv.content.split("\n")[0]).toBe("benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms");
    const json = await api.exportBenchmark("demo-bench-1", "json");
    expect(JSON.parse(json.content)).toMatchObject({ source: "demo" });
  });
});

describe("demo benchmark jobs", () => {
  it("refuses to start or cancel, lists nothing and knows no job", async () => {
    await expect(api.startBenchmarkJob(req)).rejects.toMatchObject({ code: "demo_mode" });
    await expect(api.cancelBenchmarkJob("x")).rejects.toMatchObject({ code: "demo_mode" });
    expect(await api.listBenchmarkJobs()).toEqual([]);
    await expect(api.getBenchmarkJob("x")).rejects.toMatchObject({ code: "benchmark_job_not_found" });
  });
});
