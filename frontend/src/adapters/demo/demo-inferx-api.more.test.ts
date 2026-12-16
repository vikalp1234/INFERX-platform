import type { InferxApi } from "../../application/ports/inferx-api";
import { describe, expect, it } from "vitest";
import { DemoInferxApi } from "./demo-inferx-api";
import { percentileResults } from "../../domain/statistics";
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
  it("has four records incl. one failed, all demo", async () => {
    const { items, total } = await api.listBenchmarks({ limit: 10, offset: 0 });
    expect(total).toBe(4);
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

describe("demo protocol data and percentiles", () => {
  it("marks new demo records with the protocol and a shared prompt identity, and the failed one as legacy", async () => {
    const [b1, b2, b3, b4] = await Promise.all(["demo-bench-1", "demo-bench-2", "demo-bench-3", "demo-bench-4"].map((id) => api.getBenchmark(id)));
    for (const b of [b1, b2, b4]) {
      expect(b?.protocolVersion).toBe("inferx-bench-1");
      expect(b?.promptSha256).toHaveLength(64);
      expect(b?.percentileMethod).toBe("linear interpolation between order statistics (type 7)");
    }
    expect(b1?.promptSha256).toBe(b2?.promptSha256);
    expect(b3?.protocolVersion).toBeNull();
    expect(b3?.promptSha256).toBeNull();
  });
  it("demo-bench-4 has 120 synthetic observations, a p99, and percentiles equal to the shared statistics", async () => {
    const b = await api.getBenchmark("demo-bench-4");
    expect(b.observations).toHaveLength(120);
    expect(b.source).toBe("demo");
    const ttft = b.observations.map((o) => o.ttftMs);
    expect(b.summaries.ttft_ms.percentiles).toEqual(percentileResults(ttft));
    expect(b.summaries.ttft_ms.percentiles.p99.value).not.toBeNull();
    expect(b.summaries.ttft_ms.outliers).not.toBeNull();
  });
  it("3-observation demo records show insufficient samples", async () => {
    const b = await api.getBenchmark("demo-bench-1");
    expect(b.summaries.ttft_ms.percentiles.p50).toMatchObject({ value: null, n: 3, requiredN: 5, reason: "insufficient_samples" });
  });
  it("compare warns about a protocol difference (legacy vs new) and a prompt hash difference only when both exist", async () => {
    const legacy = await api.compareBenchmarks("demo-bench-1", "demo-bench-3");
    expect(legacy.warnings).toContain("protocol version differs between the two benchmarks");
    expect(legacy.warnings).not.toContain("prompt differs between the two benchmarks (hash)");
    const same = await api.compareBenchmarks("demo-bench-1", "demo-bench-4");
    expect(same.warnings).not.toContain("protocol version differs between the two benchmarks");
  });
});

describe("demo resources", () => {
  it("returns a labelled synthetic snapshot", async () => {
    const snap = await api.getSystemResources();
    expect(snap.source).toBe("demo");
    expect(snap.gpu).toBe("not captured");
    expect(snap.note).toMatch(/synthetic/i);
    expect(snap.cpuCount).toBeGreaterThan(0);
  });
  it("gives demo records demo resource summaries, with one legacy record left without", async () => {
    const page = await api.listBenchmarks({ limit: 50, offset: 0 });
    const withResources = page.items.filter((b) => b.resources !== null);
    const without = page.items.filter((b) => b.resources === null);
    expect(withResources.length).toBeGreaterThanOrEqual(2);
    expect(without.map((b) => b.benchmarkId)).toContain("demo-bench-3");
    for (const b of withResources) expect(b.resources?.gpu).toBe("not captured");
  });
});

describe("demo evaluations", () => {
  it("serves labelled fixture history and the sample list but cannot run", async () => {
    const page = await api.listEvaluations({ limit: 10, offset: 0 });
    expect(page.total).toBeGreaterThan(0);
    const first = await api.getEvaluation(page.items[0]!.evaluationId);
    expect(first.environment["source"]).toBe("demo");
    expect((await api.listSampleDatasets()).length).toBeGreaterThan(0);
    expect((await api.listEvaluators()).map((e) => e.name)).toEqual(["exact_match", "contains", "token_f1"]);
    expect(await api.listEvaluationJobs()).toEqual([]);
    await expect(api.startEvaluationJob({} as never)).rejects.toMatchObject({ code: "demo_mode" });
    await expect(api.cancelEvaluationJob("x")).rejects.toMatchObject({ code: "demo_mode" });
    await expect(api.getEvaluation("nope")).rejects.toMatchObject({ code: "evaluation_not_found", status: 404 });
  });
  it("compares two fixtures and refuses nothing it cannot explain", async () => {
    const page = await api.listEvaluations({ limit: 10, offset: 0 });
    const ids = page.items.map((e) => e.evaluationId);
    const cmp = await api.compareEvaluations(ids[0]!, ids[1]!);
    expect(cmp.metrics.map((m) => m.metric)).toEqual(["score", "pass_rate", "ttft_ms", "total_ms"]);
  });
  it("exports a demo document with the synthetic notice", async () => {
    const page = await api.listEvaluations({ limit: 1, offset: 0 });
    const file = await api.exportEvaluation(page.items[0]!.evaluationId, "json");
    expect(file.content).toContain("Synthetic sample data");
  });
});

describe("demo observability", () => {
  it("returns a labelled synthetic summary with the real shapes", async () => {
    const s = await api.getObservabilitySummary();
    expect(s.source).toBe("demo");
    expect(s.counters.length).toBeGreaterThan(0);
    expect(s.histograms[0]?.method).toBe("histogram_bucket_upper_bound");
    expect(s.histograms.some((h) => h.p99.value === null && h.p99.reason === "insufficient_samples")).toBe(true);
  });
  it("returns demo failure events, newest first, honouring the limit", async () => {
    const all = await api.listFailureEvents(200);
    expect(all.source).toBe("demo");
    expect(all.items.length).toBeGreaterThan(2);
    for (let i = 1; i < all.items.length; i++) expect(all.items[i - 1]!.time.getTime()).toBeGreaterThanOrEqual(all.items[i]!.time.getTime());
    const two = await api.listFailureEvents(2);
    expect(two.items).toHaveLength(2);
    expect(two.items[0]).toEqual(all.items[0]);
  });
});
