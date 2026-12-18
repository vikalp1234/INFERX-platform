import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../domain/api-error";
import { BASE, benchmarkBody, comparisonBody, errorBody, evaluationBody, evaluationComparisonBody, evaluationJobBody, failureEventsBody, jobBody, modelBody, observabilitySummaryBody, runBody, tokenizeBody } from "../../test/msw-handlers";
import { server } from "../../test/server";
import { HttpInferxApi } from "./http-inferx-api";

const api = new HttpInferxApi(BASE);
const evil = "<img src=x onerror=alert(1)>";
const request = {
  prompt: "hi",
  maxNewTokens: 8,
  temperature: 0,
  topK: null,
  topP: null,
  repetitionPenalty: 1,
  seed: null,
  warmupRuns: 1,
  measuredRuns: 2,
  label: "baseline",
};

describe("tokenize", () => {
  it("maps tokens and posts the prompt", async () => {
    let body: unknown;
    server.use(
      http.post(`${BASE}/v1/tokenize`, async ({ request: r }) => {
        body = await r.json();
        return HttpResponse.json(tokenizeBody);
      }),
    );
    const result = await api.tokenize("Hello world\n");
    expect(body).toEqual({ prompt: "Hello world\n" });
    expect(result.tokenCount).toBe(3);
    expect(result.tokens[2]).toEqual({ id: 12, text: "\n" });
  });
  it("passes hostile token text through verbatim and rejects a malformed body", async () => {
    server.use(http.post(`${BASE}/v1/tokenize`, () => HttpResponse.json({ ...tokenizeBody, tokens: [{ id: 1, text: evil }] })));
    expect((await api.tokenize("x")).tokens[0]?.text).toBe(evil);
    server.use(http.post(`${BASE}/v1/tokenize`, () => HttpResponse.json({ nope: true })));
    await expect(api.tokenize("x")).rejects.toMatchObject({ code: "unexpected_response" });
  });
  it("surfaces 409 model_not_loaded", async () => {
    server.use(http.post(`${BASE}/v1/tokenize`, () => HttpResponse.json(errorBody("model_not_loaded", "model is not loaded"), { status: 409 })));
    await expect(api.tokenize("x")).rejects.toMatchObject({ code: "model_not_loaded", status: 409, requestId: "rid-1" });
  });
});

describe("getRun", () => {
  it("maps offsets and config", async () => {
    server.use(http.get(`${BASE}/v1/runs/req-1`, () => HttpResponse.json(runBody)));
    const run = await api.getRun("req-1");
    expect(run.tokenOffsetsNs).toEqual([100, 200, 300]);
    expect(run.config).toEqual({ max_new_tokens: 3 });
    expect(run.ttft).toEqual({ value: 71.3, provenance: "measured" });
  });
  it("404 becomes ApiError", async () => {
    server.use(http.get(`${BASE}/v1/runs/zzz`, () => HttpResponse.json(errorBody("run_not_found", "run not found"), { status: 404 })));
    await expect(api.getRun("zzz")).rejects.toBeInstanceOf(ApiError);
  });
});

describe("benchmarks", () => {
  it("maps a record with nullable observation metrics and live source", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/bench-1`, () => HttpResponse.json(benchmarkBody)));
    const r = await api.getBenchmark("bench-1");
    expect(r.source).toBe("live");
    expect(r.createdAt.toISOString()).toBe("2026-11-29T10:00:00.500Z");
    expect(r.observations[1]).toMatchObject({ tpotMs: null, decodeTps: null, outputTokens: 1 });
    expect(r.summaries.tpot_ms.n).toBe(1);
    expect(r.limitations).toHaveLength(1);
  });
  it("maps a failed record with partial observations and unknown status", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks`, () =>
        HttpResponse.json({
          items: [{ ...benchmarkBody, status: "failed", error_code: "inference_failed", observations: [benchmarkBody.observations[0]] }, { ...benchmarkBody, benchmark_id: "b2", status: "weird" }],
          total: 2,
          limit: 20,
          offset: 0,
        }),
      ),
    );
    const page = await api.listBenchmarks({ limit: 20, offset: 0 });
    expect(page.total).toBe(2);
    expect(page.items[0]).toMatchObject({ status: "failed", errorCode: "inference_failed" });
    expect(page.items[0]?.observations).toHaveLength(1);
    expect(page.items[1]?.status).toBe("unknown");
  });
  it("passes hostile labels through verbatim", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/bench-1`, () => HttpResponse.json({ ...benchmarkBody, label: evil })));
    expect((await api.getBenchmark("bench-1")).label).toBe(evil);
  });
  it("posts the snake_case body", async () => {
    let body: unknown;
    server.use(
      http.post(`${BASE}/v1/benchmarks`, async ({ request: r }) => {
        body = await r.json();
        return HttpResponse.json(benchmarkBody, { status: 200 });
      }),
    );
    await api.runBenchmark(request);
    expect(body).toEqual({
      prompt: "hi",
      max_new_tokens: 8,
      temperature: 0,
      top_k: null,
      top_p: null,
      repetition_penalty: 1,
      seed: null,
      warmup_runs: 1,
      measured_runs: 2,
      label: "baseline",
    });
  });
  it.each([
    [409, "model_not_loaded"],
    [422, "invalid_request"],
    [429, "overloaded"],
  ])("surfaces %i %s with its request id", async (status, code) => {
    server.use(http.post(`${BASE}/v1/benchmarks`, () => HttpResponse.json(errorBody(code, "nope", "rid-9"), { status })));
    await expect(api.runBenchmark(request)).rejects.toMatchObject({ code, status, requestId: "rid-9" });
  });
  it("maps a comparison including null delta_percent", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/compare`, ({ request: r }) => {
      const u = new URL(r.url);
      expect([u.searchParams.get("a"), u.searchParams.get("b")]).toEqual(["bench-1", "bench-2"]);
      return HttpResponse.json(comparisonBody);
    }));
    const c = await api.compareBenchmarks("bench-1", "bench-2");
    expect(c.metrics[0]).toEqual({ metric: "ttft_ms", nA: 2, nB: 2, meanA: 70, meanB: 75, delta: 5, deltaPercent: 7.1428 });
    expect(c.metrics[1]).toMatchObject({ meanA: null, delta: null, deltaPercent: null });
    expect(c.warnings).toEqual(["generation config differs"]);
  });
  it("delete resolves on 204 and rejects on 404", async () => {
    server.use(http.delete(`${BASE}/v1/benchmarks/bench-1`, () => new HttpResponse(null, { status: 204 })));
    await expect(api.deleteBenchmark("bench-1")).resolves.toBeUndefined();
    server.use(http.delete(`${BASE}/v1/benchmarks/nope`, () => HttpResponse.json(errorBody("benchmark_not_found", "benchmark not found"), { status: 404 })));
    await expect(api.deleteBenchmark("nope")).rejects.toMatchObject({ code: "benchmark_not_found" });
  });
  it("exports CSV text with the header filename, and falls back to a generated name", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks/bench-1/export`, () =>
        new HttpResponse("benchmark_id,index\nbench-1,0\n", { headers: { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="benchmark-bench-1.csv"' } }),
      ),
    );
    expect(await api.exportBenchmark("bench-1", "csv")).toEqual({ filename: "benchmark-bench-1.csv", mime: "text/csv", content: "benchmark_id,index\nbench-1,0\n" });
    server.use(http.get(`${BASE}/v1/benchmarks/b9/export`, () => new HttpResponse("x", { headers: { "Content-Type": "text/csv" } })));
    expect((await api.exportBenchmark("b9", "csv")).filename).toBe("benchmark-b9.csv");
  });
  it("exports pretty JSON", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/bench-1/export`, () => HttpResponse.json({ limitations: ["x"] })));
    const f = await api.exportBenchmark("bench-1", "json");
    expect(f).toMatchObject({ filename: "benchmark-bench-1.json", mime: "application/json" });
    expect(f.content).toBe(JSON.stringify({ limitations: ["x"] }, null, 2));
  });
});

void modelBody;

describe("benchmark jobs", () => {
  it("starts a job with the snake_case body and maps the 202 view", async () => {
    let body: unknown;
    server.use(
      http.post(`${BASE}/v1/benchmarks/jobs`, async ({ request: r }) => {
        body = await r.json();
        return HttpResponse.json(jobBody, { status: 202 });
      }),
    );
    const job = await api.startBenchmarkJob(request);
    expect(body).toMatchObject({ prompt: "hi", max_new_tokens: 8, warmup_runs: 1, measured_runs: 2, label: "baseline" });
    expect(job).toEqual({
      jobId: "job-1",
      status: "running",
      createdAt: new Date("2026-12-01T10:00:00.250Z"),
      label: "baseline",
      completedRuns: 2,
      totalRuns: 5,
      benchmarkId: null,
      errorCode: null,
      attempts: 0,
    });
  });
  it("reads the worker attempt count, and treats a missing one as 0", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/jobs/job-1`, () => HttpResponse.json({ ...jobBody, attempts: 2 })));
    expect((await api.getBenchmarkJob("job-1")).attempts).toBe(2);
    server.use(http.get(`${BASE}/v1/benchmarks/jobs/job-1`, () => HttpResponse.json(jobBody)));
    expect((await api.getBenchmarkJob("job-1")).attempts).toBe(0);
  });
  it("maps an unknown status to unknown and a finished job's benchmark id", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/jobs/job-1`, () => HttpResponse.json({ ...jobBody, status: "weird", benchmark_id: "b1" })));
    expect(await api.getBenchmarkJob("job-1")).toMatchObject({ status: "unknown", benchmarkId: "b1" });
    server.use(http.get(`${BASE}/v1/benchmarks/jobs/job-1`, () => HttpResponse.json({ ...jobBody, status: "cancelled", benchmark_id: "b1" })));
    expect((await api.getBenchmarkJob("job-1")).status).toBe("cancelled");
  });
  it("lists jobs and cancels by id", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks/jobs`, () => HttpResponse.json({ items: [jobBody] })),
      http.post(`${BASE}/v1/benchmarks/jobs/job-1/cancel`, () => HttpResponse.json({ ...jobBody, status: "cancelled" })),
    );
    expect(await api.listBenchmarkJobs()).toHaveLength(1);
    expect((await api.cancelBenchmarkJob("job-1")).status).toBe("cancelled");
  });
  it.each([
    [429, "overloaded"],
    [422, "invalid_request"],
    [409, "model_not_loaded"],
  ])("surfaces %i %s on start with its request id", async (status, code) => {
    server.use(http.post(`${BASE}/v1/benchmarks/jobs`, () => HttpResponse.json(errorBody(code, "nope", "rid-4"), { status })));
    await expectApiErr(api.startBenchmarkJob(request), code, status);
  });
  it("404 benchmark_job_not_found on poll and cancel", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks/jobs/zzz`, () => HttpResponse.json(errorBody("benchmark_job_not_found", "benchmark job not found"), { status: 404 })),
      http.post(`${BASE}/v1/benchmarks/jobs/zzz/cancel`, () => HttpResponse.json(errorBody("benchmark_job_not_found", "benchmark job not found"), { status: 404 })),
    );
    await expectApiErr(api.getBenchmarkJob("zzz"), "benchmark_job_not_found", 404);
    await expectApiErr(api.cancelBenchmarkJob("zzz"), "benchmark_job_not_found", 404);
  });
  it("maps a cancelled benchmark record", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/bench-1`, () => HttpResponse.json({ ...benchmarkBody, status: "cancelled" })));
    expect((await api.getBenchmark("bench-1")).status).toBe("cancelled");
  });
});

async function expectApiErr(promise: Promise<unknown>, code: string, status: number) {
  const err = await promise.then(
    () => null,
    (e: unknown) => e,
  );
  expect(err).toBeInstanceOf(ApiError);
  expect(err).toMatchObject({ code, status });
}

describe("protocol fields and percentiles", () => {
  it("maps the protocol fields, percentiles, outliers and method", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks/bench-1`, () =>
        HttpResponse.json({
          ...benchmarkBody,
          summaries: {
            ...benchmarkBody.summaries,
            ttft_ms: {
              n: 25,
              min: 1,
              mean: 13,
              median: 13,
              max: 25,
              percentiles: {
                p50: { value: 13, n: 25, required_n: 5, reason: null },
                p95: { value: 23.8, n: 25, required_n: 20, reason: null },
                p99: { value: null, n: 25, required_n: 100, reason: "insufficient_samples" },
              },
              outliers: 0,
            },
          },
        }),
      ),
    );
    const r = await api.getBenchmark("bench-1");
    expect(r).toMatchObject({ protocolVersion: "inferx-bench-1", promptSha256: "a".repeat(64), promptChars: 24 });
    expect(r.percentileMethod).toBe("linear interpolation between order statistics (type 7)");
    expect(r.summaries.ttft_ms.percentiles.p95).toEqual({ value: 23.8, n: 25, requiredN: 20, reason: null });
    expect(r.summaries.ttft_ms.percentiles.p99).toEqual({ value: null, n: 25, requiredN: 100, reason: "insufficient_samples" });
    expect(r.summaries.ttft_ms.outliers).toBe(0);
  });
  it("treats a legacy record or an older server (fields absent) as legacy with insufficient percentiles", async () => {
    const legacy = { ...benchmarkBody } as Record<string, unknown>;
    delete legacy["protocol_version"];
    delete legacy["prompt_sha256"];
    delete legacy["prompt_chars"];
    delete legacy["percentile_method"];
    legacy["summaries"] = { ttft_ms: { n: 3, min: 1, mean: 2, median: 2, max: 3 } };
    server.use(http.get(`${BASE}/v1/benchmarks/old`, () => HttpResponse.json(legacy)));
    const r = await api.getBenchmark("old");
    expect(r.protocolVersion).toBeNull();
    expect(r.promptSha256).toBeNull();
    expect(r.promptChars).toBeNull();
    expect(r.summaries.ttft_ms.percentiles.p50).toEqual({ value: null, n: 3, requiredN: 5, reason: "insufficient_samples" });
    expect(r.summaries.ttft_ms.outliers).toBeNull();
  });
});

const resourcesBody = {
  interval_ms: 200,
  samples: 7,
  process_cpu_percent_mean: 105.5,
  process_cpu_percent_max: 190.3,
  process_rss_mb_start: 900.5,
  process_rss_mb_max: 1010,
  process_rss_mb_end: 1005.8,
  system_cpu_percent_mean: null,
  system_ram_total_mb: 16384,
  system_ram_available_mb_min: 4096.5,
  cpu_count: 8,
  gpu: "not captured",
  error: "RuntimeError",
};

describe("benchmark resources", () => {
  it("maps the full resource summary", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/bench-1`, () => HttpResponse.json({ ...benchmarkBody, resources: resourcesBody })));
    expect((await api.getBenchmark("bench-1")).resources).toEqual({
      intervalMs: 200,
      samples: 7,
      processCpuPercentMean: 105.5,
      processCpuPercentMax: 190.3,
      processRssMbStart: 900.5,
      processRssMbMax: 1010,
      processRssMbEnd: 1005.8,
      systemCpuPercentMean: null,
      systemRamTotalMb: 16384,
      systemRamAvailableMbMin: 4096.5,
      cpuCount: 8,
      gpu: "not captured",
      error: "RuntimeError",
    });
  });
  it("treats null, absent and malformed resources as null (older server, inferx-bench-1 records)", async () => {
    for (const resources of [null, undefined, "x", [], { samples: "many" }]) {
      server.use(http.get(`${BASE}/v1/benchmarks/bench-1`, () => HttpResponse.json({ ...benchmarkBody, resources })));
      expect((await api.getBenchmark("bench-1")).resources).toBeNull();
    }
  });
});

describe("getSystemResources", () => {
  const body = {
    taken_at: "2026-12-14T09:30:00.250Z",
    process: { cpu_percent: 12.3, rss_mb: 300, threads: 4 },
    system: { cpu_count: 8, cpu_percent: 5, ram_total_mb: 16000, ram_available_mb: 800 },
    gpu: "not captured",
    provenance: "measured",
    note: "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window.",
  };
  it("maps the endpoint shape and marks it live", async () => {
    server.use(http.get(`${BASE}/v1/system/resources`, () => HttpResponse.json(body)));
    expect(await api.getSystemResources()).toEqual({
      takenAt: new Date("2026-12-14T09:30:00.250Z"),
      processCpuPercent: 12.3,
      processRssMb: 300,
      processThreads: 4,
      cpuCount: 8,
      systemCpuPercent: 5,
      ramTotalMb: 16000,
      ramAvailableMb: 800,
      gpu: "not captured",
      note: body.note,
      source: "live",
    });
  });
  it("surfaces 503 resources_unavailable as an ApiError with the request id", async () => {
    server.use(http.get(`${BASE}/v1/system/resources`, () => HttpResponse.json(errorBody("resources_unavailable", "resource readings unavailable", "rid-9"), { status: 503 })));
    await expect(api.getSystemResources()).rejects.toMatchObject({ code: "resources_unavailable", status: 503, requestId: "rid-9" });
  });
  it("rejects a malformed body", async () => {
    server.use(http.get(`${BASE}/v1/system/resources`, () => HttpResponse.json({ nope: true })));
    await expect(api.getSystemResources()).rejects.toBeInstanceOf(ApiError);
  });
});

describe("evaluations", () => {
  const request = {
    dataset: null,
    sampleDataset: "sample-arithmetic-v1",
    provenance: null,
    evaluator: "contains",
    label: "baseline",
    maxNewTokens: 8,
    temperature: 0,
    topK: null,
    topP: null,
    repetitionPenalty: 1,
    seed: null,
  };

  it("starts a job with a snake_case body and maps the job", async () => {
    let body: unknown;
    server.use(
      http.post(`${BASE}/v1/evaluations/jobs`, async ({ request: r }) => {
        body = await r.json();
        return HttpResponse.json(evaluationJobBody, { status: 202 });
      }),
    );
    const job = await api.startEvaluationJob(request);
    expect(body).toEqual({
      dataset: null,
      sample_dataset: "sample-arithmetic-v1",
      provenance: null,
      evaluator: "contains",
      label: "baseline",
      max_new_tokens: 8,
      temperature: 0,
      top_k: null,
      top_p: null,
      repetition_penalty: 1,
      seed: null,
    });
    expect(job).toMatchObject({ jobId: "ejob-1", status: "running", completedItems: 2, totalItems: 20, evaluationId: null });
  });

  it("sends an uploaded dataset with its provenance", async () => {
    let body: Record<string, unknown> = {};
    server.use(
      http.post(`${BASE}/v1/evaluations/jobs`, async ({ request: r }) => {
        body = (await r.json()) as Record<string, unknown>;
        return HttpResponse.json(evaluationJobBody, { status: 202 });
      }),
    );
    await api.startEvaluationJob({ ...request, sampleDataset: null, dataset: "x\n", provenance: { name: "n", source: "s", licence: "l" } });
    expect(body["dataset"]).toBe("x\n");
    expect(body["provenance"]).toEqual({ name: "n", source: "s", licence: "l" });
  });

  it("maps a record without any text and tolerates missing optional fields", async () => {
    server.use(http.get(`${BASE}/v1/evaluations/ev-1`, () => HttpResponse.json(evaluationBody)));
    const record = await api.getEvaluation("ev-1");
    expect(record.items).toHaveLength(3);
    expect(record.items[2]).toMatchObject({ status: "failed", score: null, failureCode: "inference_failed" });
    expect(record.summary).toMatchObject({ nScored: 2, nFailed: 1, scoreMean: 0.5, complete: true });
    expect(record.summary.ttftMs.p50).toMatchObject({ value: null, n: 2, reason: "insufficient_samples" });
    expect(record.dataset).toMatchObject({ itemCount: 3, sha256: "a".repeat(64) });
    const sparse = { ...evaluationBody, label: undefined, environment: undefined, limitations: undefined };
    server.use(http.get(`${BASE}/v1/evaluations/ev-2`, () => HttpResponse.json(sparse)));
    const lenient = await api.getEvaluation("ev-2");
    expect(lenient.label).toBeNull();
    expect(lenient.environment).toEqual({});
    expect(lenient.limitations).toEqual([]);
  });

  it("rejects a malformed body", async () => {
    server.use(http.get(`${BASE}/v1/evaluations/ev-1`, () => HttpResponse.json({ nope: true })));
    await expect(api.getEvaluation("ev-1")).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("lists, polls, cancels jobs and lists evaluations with paging", async () => {
    let query = "";
    server.use(
      http.get(`${BASE}/v1/evaluations/jobs`, () => HttpResponse.json({ items: [evaluationJobBody] })),
      http.get(`${BASE}/v1/evaluations/jobs/ejob-1`, () => HttpResponse.json(evaluationJobBody)),
      http.post(`${BASE}/v1/evaluations/jobs/ejob-1/cancel`, () => HttpResponse.json({ ...evaluationJobBody, status: "cancelled" })),
      http.get(`${BASE}/v1/evaluations`, ({ request: r }) => {
        query = new URL(r.url).search;
        return HttpResponse.json({ items: [evaluationBody], total: 1, limit: 50, offset: 0 });
      }),
    );
    expect(await api.listEvaluationJobs()).toHaveLength(1);
    expect((await api.getEvaluationJob("ejob-1")).jobId).toBe("ejob-1");
    expect((await api.cancelEvaluationJob("ejob-1")).status).toBe("cancelled");
    const page = await api.listEvaluations({ limit: 50, offset: 0 });
    expect(query).toBe("?limit=50&offset=0");
    expect(page.total).toBe(1);
  });

  it("maps a comparison and the not-comparable error", async () => {
    server.use(http.get(`${BASE}/v1/evaluations/compare`, () => HttpResponse.json(evaluationComparisonBody)));
    const cmp = await api.compareEvaluations("ev-1", "ev-2");
    expect(cmp.metrics[0]).toMatchObject({ metric: "score", meanA: 0.5, meanB: 1, delta: 0.5, deltaPercent: 100 });
    expect(cmp.warnings).toEqual(["generation config differs"]);
    server.use(http.get(`${BASE}/v1/evaluations/compare`, () => HttpResponse.json(errorBody("evaluations_not_comparable", "datasets differ"), { status: 422 })));
    await expect(api.compareEvaluations("ev-1", "ev-3")).rejects.toMatchObject({ code: "evaluations_not_comparable", status: 422 });
  });

  it("lists evaluators and samples", async () => {
    server.use(
      http.get(`${BASE}/v1/evaluators`, () => HttpResponse.json({ items: [{ name: "contains", version: "1", limitations: "lexical" }] })),
      http.get(`${BASE}/v1/evaluations/samples`, () =>
        HttpResponse.json({ items: [{ id: "sample-arithmetic-v1", name: "sample-arithmetic-v1", item_count: 20, sha256: "a".repeat(64), source: "bundled synthetic sample", licence: "project-authored" }] }),
      ),
    );
    expect(await api.listEvaluators()).toEqual([{ name: "contains", version: "1", limitations: "lexical" }]);
    expect((await api.listSampleDatasets())[0]).toMatchObject({ id: "sample-arithmetic-v1", itemCount: 20 });
  });

  it("exports json and markdown using the server file name", async () => {
    server.use(
      http.get(`${BASE}/v1/evaluations/ev-1/export`, ({ request: r }) =>
        new URL(r.url).searchParams.get("format") === "md"
          ? new HttpResponse("# Evaluation", { headers: { "Content-Type": "text/markdown", "Content-Disposition": 'attachment; filename="evaluation-ev-1.md"' } })
          : HttpResponse.json({ manifest: {} }),
      ),
    );
    expect((await api.exportEvaluation("ev-1", "md")).filename).toBe("evaluation-ev-1.md");
    const json = await api.exportEvaluation("ev-1", "json");
    expect(json).toMatchObject({ filename: "evaluation-ev-1.json", mime: "application/json" });
  });
});

describe("observability", () => {
  it("maps the summary from snake_case and marks it live", async () => {
    server.use(http.get(`${BASE}/v1/observability/summary`, () => HttpResponse.json(observabilitySummaryBody)));
    const s = await api.getObservabilitySummary();
    expect(s.source).toBe("live");
    expect(s.startedAt).toEqual(new Date("2026-12-16T08:00:00.500Z"));
    expect(s.uptimeS).toBe(125.5);
    expect(s.counters[1]).toEqual({ name: "http_requests_total", labels: { route: "/v1/runs/{request_id}", method: "GET", status_class: "4xx" }, value: 1 });
    expect(s.histograms[0]?.p95).toEqual({ value: null, n: 6, requiredN: 20, reason: "insufficient_samples" });
    expect(s.histograms[0]?.buckets).toEqual([{ le: 50, count: 5 }, { le: 100, count: 6 }]);
    expect(s.internalErrors).toBe(0);
  });
  it("tolerates missing optional lists", async () => {
    server.use(http.get(`${BASE}/v1/observability/summary`, () => HttpResponse.json({ started_at: "2026-12-16T08:00:00Z", uptime_s: 1 })));
    const s = await api.getObservabilitySummary();
    expect(s.counters).toEqual([]);
    expect(s.gauges).toEqual([]);
    expect(s.histograms).toEqual([]);
    expect(s.internalErrors).toBe(0);
  });
  it("rejects a body that is not an object", async () => {
    server.use(http.get(`${BASE}/v1/observability/summary`, () => HttpResponse.json([1, 2])));
    await expect(api.getObservabilitySummary()).rejects.toMatchObject({ code: "unexpected_response" });
    server.use(http.get(`${BASE}/v1/observability/events`, () => HttpResponse.json("nope")));
    await expect(api.listFailureEvents(10)).rejects.toMatchObject({ code: "unexpected_response" });
  });
  it("sends the limit and maps events, keeping a null error code", async () => {
    let url = "";
    server.use(
      http.get(`${BASE}/v1/observability/events`, ({ request: r }) => {
        url = r.url;
        return HttpResponse.json(failureEventsBody);
      }),
    );
    const page = await api.listFailureEvents(25);
    expect(new URL(url).searchParams.get("limit")).toBe("25");
    expect(page.dropped).toBe(3);
    expect(page.capacity).toBe(200);
    expect(page.source).toBe("live");
    expect(page.items[0]).toEqual({ time: new Date("2026-12-16T08:01:00.250Z"), requestId: "rid-1", route: "/v1/runs/{request_id}", method: "GET", status: 404, errorCode: "run_not_found", durationMs: 1.5 });
    expect(page.items[1]?.errorCode).toBeNull();
  });
  it("surfaces a 422 as an ApiError with the request id", async () => {
    server.use(http.get(`${BASE}/v1/observability/events`, () => HttpResponse.json(errorBody("invalid_request", "request validation failed (fields: limit)", "rid-4"), { status: 422 })));
    await expect(api.listFailureEvents(500)).rejects.toMatchObject({ code: "invalid_request", status: 422, requestId: "rid-4" });
  });
  it("never keeps a field the API did not document", async () => {
    server.use(http.get(`${BASE}/v1/observability/events`, () => HttpResponse.json({ ...failureEventsBody, items: [{ ...failureEventsBody.items[0], prompt: "SECRET-FIELD" }] })));
    const page = await api.listFailureEvents(5);
    expect(JSON.stringify(page)).not.toContain("SECRET-FIELD");
  });
});
