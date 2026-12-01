import { describe, expect, inject, it } from "vitest";
import { HttpInferxApi } from "../src/adapters/http/http-inferx-api";
import { ApiError } from "../src/domain/api-error";
import { DEFAULT_GENERATE_REQUEST, type GenerateRequest, type StreamEvent } from "../src/domain/generation";

// NOTE: the backend uses a FAKE model with synthetic timings. These tests prove the real HTTP
// client, SSE bytes, mapping, persistence and error paths. They say nothing about model speed.
const api = new HttpInferxApi(inject("baseUrl"));
const PROMPT_MARKER = "e2e-prompt-marker-do-not-store";
const gen = (over: Partial<GenerateRequest> = {}): GenerateRequest => ({ ...DEFAULT_GENERATE_REQUEST, prompt: `${PROMPT_MARKER} hello world`, maxNewTokens: 3, ...over });

async function collect(req: GenerateRequest, signal = new AbortController().signal): Promise<StreamEvent[]> {
  const out: StreamEvent[] = [];
  for await (const e of api.streamGenerate(req, signal)) out.push(e);
  return out;
}

async function expectApiError(promise: Promise<unknown>, code: string, status: number): Promise<ApiError> {
  const err = await promise.then(
    () => null,
    (e: unknown) => e,
  );
  expect(err).toBeInstanceOf(ApiError);
  expect(err).toMatchObject({ code, status });
  return err as ApiError;
}

describe("error paths before a model is loaded", () => {
  it("reports an unloaded model and rejects streaming with 409 model_not_loaded", async () => {
    const status = await api.getModelStatus();
    expect(status).toMatchObject({ loaded: false, state: "unloaded", controlEnabled: true });
    const gen409 = api.streamGenerate(gen(), new AbortController().signal);
    const err = await expectApiError(gen409.next(), "model_not_loaded", 409);
    expect(err.requestId).toBeTruthy();
  });
});

describe("full flow", () => {
  it("loads the model", async () => {
    expect(await api.loadModel()).toMatchObject({ loaded: true, state: "ready" });
  });

  it("tokenizes with token pieces aligned to ids", async () => {
    const r = await api.tokenize("alpha beta gamma");
    expect(r.tokenCount).toBe(3);
    expect(r.tokens.map((t) => t.text)).toEqual(["alpha", "beta", "gamma"]);
  });

  let runId = "";
  it("streams to done with mapped provenance and returns a run with offsets", async () => {
    const events = await collect(gen());
    expect(events.map((e) => e.type)).toEqual(["token", "token", "token", "done"]);
    const done = events.at(-1)!;
    if (done.type !== "done") throw new Error("expected done");
    expect(done.metrics.ttft.provenance).toBe("measured");
    expect(done.metrics.kvCacheBytes?.provenance).toBe("derived");
    runId = done.requestId;
    const run = await api.getRun(runId);
    expect(run.tokenOffsetsNs).toHaveLength(3);
    expect(run.status).toBe("completed");
    expect(JSON.stringify(run)).not.toContain(PROMPT_MARKER);
  });

  it("lists runs without any prompt text", async () => {
    const page = await api.listRuns({ limit: 10, offset: 0 });
    expect(page.items.some((r) => r.requestId === runId)).toBe(true);
    expect(JSON.stringify(page)).not.toContain(PROMPT_MARKER);
  });

  const ids: string[] = [];
  it("runs two benchmarks, lists, fetches and compares them", async () => {
    for (const label of ["e2e-a", "e2e-b"]) {
      const record = await api.runBenchmark({ ...gen(), warmupRuns: 1, measuredRuns: 3, label });
      expect(record).toMatchObject({ status: "completed", source: "live", label });
      expect(record.observations).toHaveLength(3);
      expect(record.summaries.ttft_ms.n).toBe(3);
      ids.push(record.benchmarkId);
    }
    const page = await api.listBenchmarks({ limit: 10, offset: 0 });
    expect(page.total).toBeGreaterThanOrEqual(2);
    expect((await api.getBenchmark(ids[0]!)).benchmarkId).toBe(ids[0]);
    const cmp = await api.compareBenchmarks(ids[0]!, ids[1]!);
    expect(cmp.metrics.map((m) => m.metric)).toEqual(["ttft_ms", "tpot_ms", "decode_tps", "total_ms"]);
    expect(Array.isArray(cmp.warnings)).toBe(true);
    expect(JSON.stringify(await api.getBenchmark(ids[0]!))).not.toContain(PROMPT_MARKER);
  });

  it("exports CSV and JSON", async () => {
    const csv = await api.exportBenchmark(ids[0]!, "csv");
    expect(csv.filename).toBe(`benchmark-${ids[0]}.csv`);
    expect(csv.content.split(/\r?\n/)[0]).toBe("benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms");
    const json = JSON.parse((await api.exportBenchmark(ids[0]!, "json")).content) as { limitations: string[] };
    expect(json.limitations.length).toBeGreaterThan(0);
  });

  it("deletes benchmarks and reports 404 afterwards", async () => {
    await api.deleteBenchmark(ids[0]!);
    await expectApiError(api.getBenchmark(ids[0]!), "benchmark_not_found", 404);
    await api.deleteBenchmark(ids[1]!);
  });
});

describe("overload, abort and busy paths", () => {
  it("aborting mid-stream releases the model so the next request succeeds", async () => {
    const ac = new AbortController();
    const long = api.streamGenerate(gen({ maxNewTokens: 60 }), ac.signal);
    expect((await long.next()).value).toMatchObject({ type: "token" });
    ac.abort();
    expect((await long.next()).done).toBe(true);
    // The gate is released shortly after the disconnect is noticed; poll rather than sleep.
    const started = Date.now();
    let events: StreamEvent[] = [];
    for (let attempt = 0; attempt < 60; attempt += 1) {
      try {
        events = await collect(gen());
        break;
      } catch (err) {
        if (!(err instanceof ApiError) || err.code !== "overloaded") throw err;
        await new Promise((r) => setTimeout(r, 100));
      }
    }
    expect(events.at(-1)?.type).toBe("done");
    expect(Date.now() - started).toBeLessThan(5000);
  });

  it("a second concurrent stream beyond the gate is rejected with 429 overloaded", async () => {
    const ac = new AbortController();
    const first = api.streamGenerate(gen({ maxNewTokens: 60 }), ac.signal);
    expect((await first.next()).value).toMatchObject({ type: "token" });
    await expectApiError(api.streamGenerate(gen(), new AbortController().signal).next(), "overloaded", 429);
    ac.abort();
    await first.next();
  });

  it("unloading during a stream is refused with model_busy", async () => {
    // let the previous abort release the gate
    for (let i = 0; i < 60; i += 1) {
      const s = await api.getModelStatus();
      if (s.state === "ready") break;
      await new Promise((r) => setTimeout(r, 100));
    }
    const ac = new AbortController();
    const stream = api.streamGenerate(gen({ maxNewTokens: 60 }), ac.signal);
    expect((await stream.next()).value).toMatchObject({ type: "token" });
    await expectApiError(api.unloadModel(), "model_busy", 409);
    ac.abort();
    await stream.next();
  });

  it("unloads once idle", async () => {
    let last = "";
    for (let i = 0; i < 60; i += 1) {
      try {
        last = (await api.unloadModel()).state;
        break;
      } catch (err) {
        if (!(err instanceof ApiError) || err.code !== "model_busy") throw err;
        await new Promise((r) => setTimeout(r, 100));
      }
    }
    expect(last).toBe("unloaded");
  });
});
