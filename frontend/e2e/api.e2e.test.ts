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

describe("statistics and protocol", () => {
  // The fake model has identical synthetic timings, so these tests check structure, thresholds and
  // the protocol fields, not any real distribution.
  const bench = (measuredRuns: number) => api.runBenchmark({ ...gen(), warmupRuns: 0, measuredRuns, label: null });

  it("loads the model again", async () => {
    await waitIdle();
    expect(await api.loadModel()).toMatchObject({ state: "ready" });
  });

  it("5 runs: p50 present, p95 and p99 insufficient with the right required counts; protocol fields set", async () => {
    await waitIdle();
    const r = await bench(5);
    expect(r.protocolVersion).toBe("inferx-bench-2");
    expect(r.promptChars).toBe(gen().prompt.length);
    expect(r.promptSha256).toMatch(/^[0-9a-f]{64}$/);
    expect(r.percentileMethod).toBe("linear interpolation between order statistics (type 7)");
    const p = r.summaries.ttft_ms.percentiles;
    expect(p.p50.value).not.toBeNull();
    expect(p.p95).toMatchObject({ value: null, n: 5, requiredN: 20, reason: "insufficient_samples" });
    expect(p.p99).toMatchObject({ value: null, n: 5, requiredN: 100, reason: "insufficient_samples" });
    expect(r.summaries.ttft_ms.outliers).toBeNull();
    expect(JSON.stringify(r)).not.toContain(PROMPT_MARKER);
  });

  it("25 runs give a p95 but no p99; 100 runs give a p99", async () => {
    await waitIdle();
    const r25 = await bench(25);
    expect(r25.summaries.total_ms.percentiles.p95.value).not.toBeNull();
    expect(r25.summaries.total_ms.percentiles.p99.value).toBeNull();
    expect(r25.summaries.total_ms.outliers).toBe(0);
    await waitIdle();
    const r100 = await bench(100);
    expect(r100.summaries.total_ms.percentiles.p99).toMatchObject({ n: 100, requiredN: 100, reason: null });
    expect(r100.summaries.total_ms.percentiles.p99.value).not.toBeNull();
  });

  it("201 runs are rejected with 422 before any job starts; the CSV header is unchanged", async () => {
    await waitIdle();
    const before = (await api.listBenchmarkJobs()).length;
    await expectApiError(api.startBenchmarkJob({ ...gen(), warmupRuns: 0, measuredRuns: 201, label: null }), "invalid_request", 422);
    await expectApiError(bench(201), "invalid_request", 422);
    expect((await api.listBenchmarkJobs()).length).toBe(before);
    const page = await api.listBenchmarks({ limit: 1, offset: 0 });
    const csv = await api.exportBenchmark(page.items[0]!.benchmarkId, "csv");
    expect(csv.content.split(/\r?\n/)[0]).toBe("benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms");
  });
});

describe("resources (real psutil probe, fake model)", () => {
  const bench = (measuredRuns: number) => api.runBenchmark({ ...gen(), warmupRuns: 0, measuredRuns, label: null });
  it("a 5-run benchmark records protocol 2 and a resources summary with real readings", async () => {
    await waitIdle();
    const r = await bench(5);
    expect(r.protocolVersion).toBe("inferx-bench-2");
    expect(r.resources).not.toBeNull();
    const res = r.resources!;
    expect(res.samples).toBeGreaterThanOrEqual(2);
    expect(res.intervalMs).toBe(50);
    expect(res.gpu).toBe("not captured");
    expect(res.processRssMbStart).toBeGreaterThan(0);
    expect(res.processRssMbMax).toBeGreaterThanOrEqual(res.processRssMbStart);
    expect(res.systemRamTotalMb).toBeGreaterThan(0);
    expect(res.cpuCount).toBeGreaterThanOrEqual(1);
    expect(res.error).toBeNull();
    expect(r.environment["cpu_count"]).toMatch(/^\d+$/);
    expect(r.environment["ram_total_mb"]).toMatch(/^\d+$/);
    expect(JSON.stringify(r)).not.toContain(PROMPT_MARKER);
  });

  it("GET /v1/system/resources has the documented shape", async () => {
    const s = await api.getSystemResources();
    expect(s.source).toBe("live");
    expect(s.gpu).toBe("not captured");
    expect(s.processRssMb).toBeGreaterThan(0);
    expect(s.processThreads).toBeGreaterThanOrEqual(1);
    expect(s.systemCpuPercent).toBeGreaterThanOrEqual(0);
    expect(s.ramAvailableMb).toBeGreaterThan(0);
    expect(s.ramAvailableMb).toBeLessThanOrEqual(s.ramTotalMb);
    expect(s.note).toMatch(/0\.1 s/);
    expect(Number.isNaN(s.takenAt.getTime())).toBe(false);
  });

  it("four concurrent snapshot calls all succeed with valid numbers", async () => {
    const all = await Promise.all([1, 2, 3, 4].map(() => api.getSystemResources()));
    for (const s of all) {
      expect(s.processRssMb).toBeGreaterThan(0);
      expect(s.systemCpuPercent).toBeGreaterThanOrEqual(0);
      expect(s.systemCpuPercent).toBeLessThanOrEqual(100);
    }
  });
});

// Experiments have no frontend adapter until Plan D, so these use plain fetch against the real API.
describe("experiments (plain fetch, fake model)", () => {
  const base = inject("baseUrl");
  const EXPERIMENT_PROMPT = `${PROMPT_MARKER} experiment prompt`;

  type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  type Point = { label: string; benchmark: { prompt_tokens: number } };

  async function call(method: string, path: string, body?: unknown) {
    const response = await fetch(`${base}${path}`, {
      method,
      headers: body === undefined ? {} : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    return { status: response.status, text, headers: response.headers, json: () => JSON.parse(text) as Json };
  }

  async function finish(runId: string) {
    for (let i = 0; i < 200; i += 1) {
      const run = (await call("GET", `/v1/experiment-runs/${runId}`)).json();
      if (run.status !== "running") return run;
      await new Promise((r) => setTimeout(r, 50));
    }
    throw new Error("experiment run did not finish");
  }

  const repeat = (over: Record<string, unknown> = {}) => ({
    name: "e2e-repeat", question: "Is it stable?", kind: "repeat", prompt: EXPERIMENT_PROMPT,
    warmup_runs: 0, measured_runs: 3, max_new_tokens: 3, ...over,
  });
  const sweep = (over: Record<string, unknown> = {}) => ({
    name: "e2e-sweep", question: "Context cost?", kind: "context_sweep", sweep_targets: [64, 16],
    warmup_runs: 0, measured_runs: 3, ...over,
  });

  it("loads the model", async () => {
    await waitIdle();
    expect(await api.loadModel()).toMatchObject({ state: "ready" });
  });

  it("creates a repeat experiment, rejects a wrong prompt, runs it and reads results and both reports", async () => {
    const created = await call("POST", "/v1/experiments", repeat());
    expect(created.status).toBe(201);
    expect(created.text).not.toContain(PROMPT_MARKER);
    const experiment = created.json();
    expect(experiment.prompt_sha256).toMatch(/^[0-9a-f]{64}$/);
    const runsUrl = `/v1/experiments/${experiment.experiment_id}/runs`;

    const wrong = await call("POST", runsUrl, { prompt: `${PROMPT_MARKER} something else` });
    expect(wrong.status).toBe(422);
    expect(wrong.json().error.code).toBe("prompt_hash_mismatch");
    expect(wrong.text).not.toContain(PROMPT_MARKER);
    expect((await call("GET", runsUrl)).json().items).toHaveLength(0);

    const started = await call("POST", runsUrl, { prompt: EXPERIMENT_PROMPT });
    expect(started.status).toBe(202);
    const run = await finish(started.json().run_id);
    expect(run).toMatchObject({ status: "completed", points_done: 1, error_code: null });

    const results = (await call("GET", `/v1/experiments/${experiment.experiment_id}/results`)).json();
    expect(results.points).toHaveLength(1);
    expect(results.points[0].benchmark).toMatchObject({ protocol_version: "inferx-bench-2", experiment_id: experiment.experiment_id });
    expect(results.points[0].benchmark.observations).toHaveLength(3);
    expect(results.points[0].kv_cache_estimate).toBeNull();

    const md = await call("GET", `/v1/experiments/${experiment.experiment_id}/report?format=md`);
    const html = await call("GET", `/v1/experiments/${experiment.experiment_id}/report?format=html`);
    expect(md.headers.get("content-type")).toBe("text/markdown; charset=utf-8");
    expect(html.headers.get("content-type")).toBe("text/html; charset=utf-8");
    for (const body of [md.text, html.text]) {
      expect(body).toContain("Methodology");
      expect(body).toContain("inferx-bench-2");
      expect(body).not.toContain(PROMPT_MARKER);
    }
    expect(html.text).not.toMatch(/<script/i);
  });

  it("runs a context sweep: ordered points, observed tokens, derived KV bytes, reports", async () => {
    const experiment = (await call("POST", "/v1/experiments", sweep())).json();
    expect(experiment.sweep_targets).toEqual([16, 64]);
    const run = await finish((await call("POST", `/v1/experiments/${experiment.experiment_id}/runs`, {})).json().run_id);
    expect(run).toMatchObject({ status: "completed", points_planned: 2, points_done: 2 });
    const results = (await call("GET", `/v1/experiments/${experiment.experiment_id}/results`)).json();
    expect((results.points as Point[]).map((p) => p.label)).toEqual(["context=16 tokens", "context=64 tokens"]);
    expect((results.points as Point[]).map((p) => p.benchmark.prompt_tokens)).toEqual([16, 64]);
    for (const point of results.points) {
      expect(point.kv_cache_estimate.provenance).toBe("derived");
      expect(point.kv_cache_estimate.bytes).toBeGreaterThan(0);
    }
    expect(results.warnings).toEqual([]);
    const md = await call("GET", `/v1/experiments/${experiment.experiment_id}/report`);
    expect(md.status).toBe(200);
    expect(md.text).toContain("derived");
  });

  it("cancels a long sweep with partial results, refuses delete while running, then deletes", async () => {
    const experiment = (await call("POST", "/v1/experiments", sweep({ measured_runs: 60 }))).json();
    const id = experiment.experiment_id;
    const started = (await call("POST", `/v1/experiments/${id}/runs`, {})).json();
    expect((await call("POST", `/v1/experiments/${id}/runs`, {})).status).toBe(429);
    const blocked = await call("DELETE", `/v1/experiments/${id}`);
    expect(blocked.status).toBe(409);
    expect(blocked.json().error.code).toBe("experiment_running");
    await new Promise((r) => setTimeout(r, 400));
    expect((await call("POST", `/v1/experiment-runs/${started.run_id}/cancel`)).status).toBe(200);
    const run = await finish(started.run_id);
    expect(run.status).toBe("cancelled");
    const results = (await call("GET", `/v1/experiments/${id}/results`)).json();
    expect(results.points[0].benchmark.status).toBe("cancelled");
    expect(results.points[0].benchmark.observations.length).toBeGreaterThan(0);
    expect(results.points[0].benchmark.observations.length).toBeLessThan(60);
    expect((await call("GET", `/v1/experiments/${id}/report?format=html`)).status).toBe(200);
    await waitIdle();
    expect((await call("DELETE", `/v1/experiments/${id}`)).status).toBe(204);
    const gone = await call("GET", `/v1/experiments/${id}`);
    expect(gone.status).toBe(404);
    expect(gone.json().error.code).toBe("experiment_not_found");
  });
});

describe("experiments through the real adapter (fake model)", () => {
  const TEXT = `${PROMPT_MARKER} adapter experiment`;
  const req = (over: Record<string, unknown> = {}) => ({
    name: "adapter-repeat", question: "Is it stable?", kind: "repeat" as const, prompt: TEXT as string | null,
    sweepTargets: null as number[] | null, warmupRuns: 0, measuredRuns: 3, maxNewTokens: 3 as number | null, ...over,
  });

  async function until(runId: string) {
    for (let i = 0; i < 200; i += 1) {
      const run = await api.getExperimentRun(runId);
      if (run.status !== "running") return run;
      await new Promise((r) => setTimeout(r, 50));
    }
    throw new Error("run did not finish");
  }

  it("creates, runs, reads results and reports, lists active runs, and never returns the prompt", async () => {
    await waitIdle();
    await api.loadModel();
    const created = await api.createExperiment(req());
    expect(created).toMatchObject({ kind: "repeat", source: "live", promptChars: TEXT.length });
    expect(created.promptSha256).toMatch(/^[0-9a-f]{64}$/);
    expect((await api.listExperiments({ limit: 50, offset: 0 })).items.map((e) => e.experimentId)).toContain(created.experimentId);

    expect(await api.listActiveExperimentRuns()).toEqual([]);
    await expectApiError(api.startExperimentRun(created.experimentId, `${PROMPT_MARKER} other text`), "prompt_hash_mismatch", 422);
    expect(await api.listExperimentRuns(created.experimentId)).toHaveLength(0);

    const started = await api.startExperimentRun(created.experimentId, TEXT);
    expect(started.status).toBe("running");
    expect((await api.listActiveExperimentRuns()).map((r) => r.runId)).toEqual([started.runId]);
    const done = await until(started.runId);
    expect(done).toMatchObject({ status: "completed", pointsDone: 1 });
    expect(await api.listActiveExperimentRuns()).toEqual([]);

    const results = await api.getExperimentResults(created.experimentId, started.runId);
    expect(results.points).toHaveLength(1);
    expect(results.points[0]?.benchmark.observations).toHaveLength(3);
    expect(results.percentileMethod).toMatch(/type 7/);
    const md = await api.exportExperimentReport(created.experimentId, "md");
    const html = await api.exportExperimentReport(created.experimentId, "html", started.runId);
    expect(md).toMatchObject({ filename: `experiment-${created.experimentId}.md`, mime: "text/markdown" });
    expect(html.mime).toBe("text/html");
    for (const text of [JSON.stringify(created), JSON.stringify(results), md.content, html.content]) expect(text).not.toContain(PROMPT_MARKER);
  });

  it("cancels a long sweep keeping a partial point, then deletes it", async () => {
    await waitIdle();
    const created = await api.createExperiment(req({ name: "adapter-sweep", kind: "context_sweep", prompt: null, sweepTargets: [16, 64], measuredRuns: 60, maxNewTokens: null }));
    const started = await api.startExperimentRun(created.experimentId, null);
    await expectApiError(api.startExperimentRun(created.experimentId, null), "overloaded", 429);
    await expectApiError(api.deleteExperiment(created.experimentId), "experiment_running", 409);
    await new Promise((r) => setTimeout(r, 400));
    await api.cancelExperimentRun(started.runId);
    expect((await until(started.runId)).status).toBe("cancelled");
    const results = await api.getExperimentResults(created.experimentId);
    expect(results.points[0]?.benchmark.status).toBe("cancelled");
    expect(results.points[0]?.benchmark.observations.length).toBeLessThan(60);
    await waitIdle();
    await api.deleteExperiment(created.experimentId);
    await expectApiError(api.getExperimentResults(created.experimentId), "experiment_not_found", 404);
  });
});

describe("evaluations through the real adapter (fake model)", () => {
  const evalReq = (over: Record<string, unknown> = {}) => ({
    dataset: null as string | null,
    sampleDataset: "sample-arithmetic-v1" as string | null,
    provenance: null as { name: string; source: string; licence: string } | null,
    evaluator: "contains",
    label: "e2e-eval",
    maxNewTokens: 3,
    temperature: 0,
    topK: null,
    topP: null,
    repetitionPenalty: 1,
    seed: null,
    ...over,
  });

  async function finish(jobId: string) {
    for (let i = 0; i < 400; i += 1) {
      const job = await api.getEvaluationJob(jobId);
      if (job.status !== "queued" && job.status !== "running") return job;
      await new Promise((r) => setTimeout(r, 50));
    }
    throw new Error("evaluation did not finish");
  }

  it("runs the sample dataset, stores scores only and exports no text", async () => {
    await waitIdle();
    expect((await api.listEvaluators()).map((e) => e.name)).toEqual(["exact_match", "contains", "token_f1"]);
    expect((await api.listSampleDatasets())[0]).toMatchObject({ id: "sample-arithmetic-v1", itemCount: 20 });
    const started = await api.startEvaluationJob(evalReq());
    const job = await finish(started.jobId);
    expect(job.status).toBe("completed");
    const record = await api.getEvaluation(job.evaluationId as string);
    expect(record.items).toHaveLength(20);
    expect(typeof record.summary.scoreMean).toBe("number");
    expect(record.summary.complete).toBe(true);
    const json = await api.exportEvaluation(record.evaluationId, "json");
    const parsed = JSON.stringify(JSON.parse(json.content), (k, v: unknown) => (["prompt", "reference", "text", "output"].includes(k) ? (() => { throw new Error(`text key ${k}`); })() : v));
    expect(parsed).toContain(record.evaluationId);
    expect((await api.exportEvaluation(record.evaluationId, "md")).content).toContain("Evaluation");
  });

  it("compares two completed evaluations and rejects a third start while one runs", async () => {
    await waitIdle();
    const first = (await finish((await api.startEvaluationJob(evalReq({ label: "e2e-a" }))).jobId)).evaluationId as string;
    const second = await api.startEvaluationJob(evalReq({ label: "e2e-b" }));
    await expectApiError(api.startEvaluationJob(evalReq()), "overloaded", 429);
    const secondId = (await finish(second.jobId)).evaluationId as string;
    const cmp = await api.compareEvaluations(first, secondId);
    expect(cmp.metrics.map((m) => m.metric)).toContain("score");
    await expectApiError(api.getEvaluation("does-not-exist"), "evaluation_not_found", 404);
    await expectApiError(api.getEvaluationJob("nope"), "evaluation_job_not_found", 404);
  });

  it("rejects a malformed dataset with invalid_dataset and never echoes its text", async () => {
    await waitIdle();
    const marker = "e2e-dataset-marker-do-not-echo";
    const err = await expectApiError(
      api.startEvaluationJob(evalReq({ sampleDataset: null, dataset: `{"prompt":"${marker}"}\n`, provenance: { name: "n", source: "s", licence: "l" } })),
      "invalid_dataset",
      422,
    );
    expect(err.message).not.toContain(marker);
  });
});

describe("observability through the real adapter (fake model)", () => {
  const base = inject("baseUrl");
  const marker = "e2e-observability-marker-do-not-store";
  const count = (s: Awaited<ReturnType<typeof api.getObservabilitySummary>>, name: string, where: Record<string, string>) =>
    s.counters.filter((c) => c.name === name && Object.entries(where).every(([k, v]) => c.labels[k] === v)).reduce((n, c) => n + c.value, 0);

  it("counts a generate, a stream and a 404, records the 404 as a failure event and never holds the prompt", async () => {
    await waitIdle();
    const before = await api.getObservabilitySummary();
    await fetch(`${base}/v1/generate`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ prompt: `${marker} generate`, max_new_tokens: 3 }) });
    expect((await collect(gen({ prompt: `${marker} stream` }))).at(-1)?.type).toBe("done");
    const missing = await fetch(`${base}/v1/runs/${marker}`);
    expect(missing.status).toBe(404);
    const requestId = missing.headers.get("x-request-id") as string;

    const after = await api.getObservabilitySummary();
    const delta = (name: string, where: Record<string, string>) => count(after, name, where) - count(before, name, where);
    expect(delta("http_requests_total", { route: "/v1/generate", status_class: "2xx" })).toBe(1);
    expect(delta("http_requests_total", { route: "/v1/generate/stream", status_class: "2xx" })).toBe(1);
    expect(delta("http_requests_total", { route: "/v1/runs/{request_id}", status_class: "4xx" })).toBe(1);
    expect(delta("inference_total", { kind: "generate", outcome: "completed" })).toBe(1);
    expect(delta("inference_total", { kind: "stream", outcome: "completed" })).toBe(1);

    const events = await api.listFailureEvents(200);
    const event = events.items.find((e) => e.requestId === requestId);
    expect(event).toMatchObject({ route: "/v1/runs/{request_id}", method: "GET", status: 404, errorCode: "run_not_found" });
    const bodies = JSON.stringify(after) + JSON.stringify(events) + (await (await fetch(`${base}/v1/observability/summary`)).text());
    expect(bodies).not.toContain(marker);
  });

  it("counts a stream cut by the client as aborted, not as an error", async () => {
    await waitIdle();
    const before = await api.getObservabilitySummary();
    const ac = new AbortController();
    const it = api.streamGenerate(gen({ maxNewTokens: 40 }), ac.signal);
    await it.next();
    ac.abort();
    await it.return(undefined).catch(() => undefined);
    let delta = 0;
    for (let i = 0; i < 60 && delta === 0; i += 1) {
      await new Promise((r) => setTimeout(r, 100));
      delta = count(await api.getObservabilitySummary(), "http_requests_total", { route: "/v1/generate/stream", status_class: "aborted" }) - count(before, "http_requests_total", { route: "/v1/generate/stream", status_class: "aborted" });
    }
    expect(delta).toBe(1);
    await waitIdle();
  });

  it("rejects a limit above 200 with invalid_request", async () => {
    const res = await fetch(`${base}/v1/observability/events?limit=201`);
    expect(res.status).toBe(422);
    expect(((await res.json()) as { error: { code: string } }).error.code).toBe("invalid_request");
    await expectApiError(api.listFailureEvents(201), "invalid_request", 422);
  });
});
