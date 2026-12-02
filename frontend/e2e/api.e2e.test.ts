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

async function waitIdle() {
  for (let i = 0; i < 80; i += 1) {
    const jobs = await api.listBenchmarkJobs();
    const status = await api.getModelStatus();
    if (!jobs.some((j) => j.status === "queued" || j.status === "running") && status.state === "ready") return;
    await new Promise((r) => setTimeout(r, 100));
  }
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

describe("queued client disconnect", () => {
  it("a client that leaves the waiting room frees its place promptly and does not disturb the running stream", async () => {
    for (let i = 0; i < 60; i += 1) {
      if ((await api.getModelStatus()).state === "ready") break;
      await new Promise((r) => setTimeout(r, 100));
    }
    const holder = new AbortController();
    const first = api.streamGenerate(gen({ maxNewTokens: 60 }), holder.signal);
    expect((await first.next()).value).toMatchObject({ type: "token" });
    const leaverAbort = new AbortController();
    const leaver = api.streamGenerate(gen(), leaverAbort.signal);
    const leaving = leaver.next();
    await new Promise((r) => setTimeout(r, 200)); // it is queued now (waiting room holds one)
    leaverAbort.abort();
    await leaving.catch(() => undefined);
    await new Promise((r) => setTimeout(r, 400)); // the server polls for disconnects (< 0.5 s)
    // If the leaver still occupied the waiting room this would be rejected with 429 right away.
    const next = api.streamGenerate(gen(), new AbortController().signal);
    const outcome = await Promise.race([
      next.next().then(
        () => "started",
        (e: unknown) => (e instanceof ApiError ? e.code : "error"),
      ),
      new Promise<string>((r) => setTimeout(() => r("queued"), 500)),
    ]);
    expect(["queued", "started"]).toContain(outcome);
    // the running stream is unaffected
    expect((await first.next()).value).toMatchObject({ type: "token" });
    holder.abort();
    await first.next();
    await next.return(undefined);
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

  it("a stream beyond the gate and the waiting room is rejected with 429 overloaded", async () => {
    const holder = new AbortController();
    const first = api.streamGenerate(gen({ maxNewTokens: 60 }), holder.signal);
    expect((await first.next()).value).toMatchObject({ type: "token" });
    const waiterAbort = new AbortController();
    const waiter = api.streamGenerate(gen(), waiterAbort.signal);
    const waiting = waiter.next(); // admitted to the waiting room, pending until a slot frees
    await new Promise((r) => setTimeout(r, 200));
    await expectApiError(api.streamGenerate(gen(), new AbortController().signal).next(), "overloaded", 429);
    waiterAbort.abort();
    await waiting.catch(() => undefined);
    holder.abort();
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

describe("background benchmark jobs", () => {
  const jobRequest = (over: Record<string, unknown> = {}) => ({ ...gen(), warmupRuns: 0, measuredRuns: 20, label: null, ...over });

  it("loads the model again", async () => {
    expect(await api.loadModel()).toMatchObject({ state: "ready" });
  });

  it("runs a job to completion and the finished record resolves", async () => {
    await waitIdle();
    const started = await api.startBenchmarkJob(jobRequest({ measuredRuns: 3 }));
    expect(["queued", "running", "completed"]).toContain(started.status);
    let job = started;
    for (let i = 0; i < 100 && job.status !== "completed"; i += 1) {
      await new Promise((r) => setTimeout(r, 50));
      job = await api.getBenchmarkJob(started.jobId);
    }
    expect(job.status).toBe("completed");
    expect(job.benchmarkId).toBeTruthy();
    expect((await api.getBenchmark(job.benchmarkId as string)).observations).toHaveLength(3);
  });

  it("shows progress, rejects a second start with 429, then cancels with partial results and frees the model", async () => {
    await waitIdle();
    const started = await api.startBenchmarkJob(jobRequest());
    let job = started;
    for (let i = 0; i < 100 && job.completedRuns < 2; i += 1) {
      await new Promise((r) => setTimeout(r, 50));
      job = await api.getBenchmarkJob(started.jobId);
    }
    expect(job.completedRuns).toBeGreaterThanOrEqual(2);
    expect(job.status).toBe("running");
    await expectApiError(api.startBenchmarkJob(jobRequest()), "overloaded", 429);
    const cancelRequested = Date.now();
    await api.cancelBenchmarkJob(started.jobId);
    for (let i = 0; i < 100 && job.status !== "cancelled"; i += 1) {
      await new Promise((r) => setTimeout(r, 25));
      job = await api.getBenchmarkJob(started.jobId);
    }
    expect(job.status).toBe("cancelled");
    expect(Date.now() - cancelRequested).toBeLessThan(2000); // one fake generation is ~50 ms
    const record = await api.getBenchmark(job.benchmarkId as string);
    expect(record.status).toBe("cancelled");
    expect(record.observations.length).toBeGreaterThanOrEqual(2);
    expect(record.observations.length).toBeLessThan(20);
    await waitIdle();
    expect((await collect(gen())).at(-1)?.type).toBe("done"); // the model accepts the next request
  });

  it("cancel is idempotent on a finished job and unknown jobs are 404", async () => {
    const jobs = await api.listBenchmarkJobs();
    const finished = jobs.find((j) => j.status === "cancelled") as NonNullable<(typeof jobs)[number]>;
    expect((await api.cancelBenchmarkJob(finished.jobId)).status).toBe("cancelled");
    await expectApiError(api.getBenchmarkJob("no-such-job"), "benchmark_job_not_found", 404);
    await expectApiError(api.cancelBenchmarkJob("no-such-job"), "benchmark_job_not_found", 404);
  });

  it("keeps the synchronous benchmark route working and never exposes prompt text in jobs", async () => {
    await waitIdle();
    const record = await api.runBenchmark({ ...gen(), warmupRuns: 0, measuredRuns: 2, label: "sync" });
    expect(record.status).toBe("completed");
    expect(JSON.stringify(await api.listBenchmarkJobs())).not.toContain(PROMPT_MARKER);
  });
});
