import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../domain/api-error";
import { BASE, errorBody, modelBody, okHandlers, runBody } from "../../test/msw-handlers";
import { server } from "../../test/server";
import { HttpInferxApi } from "./http-inferx-api";

const api = new HttpInferxApi(BASE);

describe("HttpInferxApi model status", () => {
  it("maps the status and control flag", async () => {
    server.use(...okHandlers);
    expect(api.mode).toBe("live");
    expect(await api.getModelStatus()).toEqual({
      loaded: true,
      state: "ready",
      modelId: modelBody.model_id,
      revision: modelBody.revision,
      controlEnabled: true,
      engine: { name: "transformers", version: "5.0", capabilities: { ...modelBody.engine.capabilities }, precisions: [] },
    });
  });

  it("maps a server that reports no engine to null, and a malformed one to null", async () => {
    const { engine: _drop, ...older } = modelBody;
    void _drop;
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json(older)));
    expect((await api.getModelStatus()).engine).toBeNull();
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, engine: { name: 7 } })));
    expect((await api.getModelStatus()).engine).toBeNull();
  });

  it("treats a non-boolean capability flag as false and a missing one as false", async () => {
    const caps = { ...modelBody.engine.capabilities, seed: "yes" } as Record<string, unknown>;
    delete caps["top_k"];
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, engine: { ...modelBody.engine, capabilities: caps } })));
    const engine = (await api.getModelStatus()).engine;
    expect(engine?.capabilities.seed).toBe(false);
    expect(engine?.capabilities.top_k).toBe(false);
    expect(engine?.capabilities.streaming).toBe(true);
  });

  it("maps an unknown future state to unknown and ignores extra fields", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, state: "hibernating", extra: { a: 1 } })));
    const status = await api.getModelStatus();
    expect(status.state).toBe("unknown");
    expect("extra" in status).toBe(false);
  });

  it("treats a missing control_enabled as false", async () => {
    const { control_enabled: _drop, ...older } = modelBody;
    void _drop;
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json(older)));
    expect((await api.getModelStatus()).controlEnabled).toBe(false);
  });

  it("returns hostile strings verbatim as text", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, model_id: evil })));
    expect((await api.getModelStatus()).modelId).toBe(evil);
  });

  it("load and unload post and return the new status", async () => {
    server.use(...okHandlers);
    expect((await api.loadModel()).state).toBe("ready");
    expect((await api.unloadModel()).state).toBe("unloaded");
  });
});

describe("HttpInferxApi runs", () => {
  it("maps a run with measured provenance and a real Date", async () => {
    let url = "";
    server.use(
      http.get(`${BASE}/v1/runs`, ({ request }) => {
        url = request.url;
        return HttpResponse.json({ items: [runBody], total: 7, limit: 10, offset: 0 });
      }),
    );
    const page = await api.listRuns({ limit: 10, offset: 20, status: "failed" });
    expect(new URL(url).search).toBe("?limit=10&offset=20&status=failed");
    expect(page.total).toBe(7);
    const run = page.items[0]!;
    expect(run.requestId).toBe("req-1");
    expect(run.createdAt.toISOString()).toBe("2026-11-28T12:00:00.123Z");
    expect(run.ttft).toEqual({ value: 71.3, provenance: "measured" });
    expect(run.decodeTps.provenance).toBe("measured");
    expect(run.source).toBe("live");
    expect(run.environment).toEqual({ python: "3.12.16", device: "cpu" });
  });

  it("keeps null metrics null and tolerates unknown kind/status", async () => {
    server.use(
      http.get(`${BASE}/v1/runs`, () =>
        HttpResponse.json({
          items: [{ ...runBody, tpot_ms: null, decode_tps: null, kind: "batch", status: "paused", prompt_tokens: null }],
          total: 1,
          limit: 10,
          offset: 0,
        }),
      ),
    );
    const run = (await api.listRuns({ limit: 10, offset: 0 })).items[0]!;
    expect(run.tpot.value).toBeNull();
    expect(run.decodeTps.value).toBeNull();
    expect(run.kind).toBe("unknown");
    expect(run.status).toBe("unknown");
    expect(run.promptTokens).toBeNull();
  });
});

describe("HttpInferxApi errors", () => {
  it("parses the error envelope (409 model_busy)", async () => {
    server.use(http.post(`${BASE}/v1/model/unload`, () => HttpResponse.json(errorBody("model_busy", "model is serving inference", "rid-9"), { status: 409 })));
    const error = await api.unloadModel().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: "model_busy", status: 409, requestId: "rid-9", message: "model is serving inference" });
  });

  it("parses 403 control_disabled", async () => {
    server.use(http.post(`${BASE}/v1/model/load`, () => HttpResponse.json(errorBody("control_disabled", "model control is disabled"), { status: 403 })));
    await expect(api.loadModel()).rejects.toMatchObject({ code: "control_disabled", status: 403 });
  });

  it("turns an HTML 502 into unexpected_response", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => new HttpResponse("<html>Bad Gateway</html>", { status: 502, headers: { "content-type": "text/html" } })));
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "unexpected_response", status: 502, requestId: null });
  });

  it("turns a 200 with a non-JSON body into unexpected_response", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => new HttpResponse("hello", { status: 200 })));
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("turns a malformed JSON shape into unexpected_response", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ nope: true })));
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("turns a network failure into network_error", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.error()));
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "network_error", status: 0 });
  });
});

describe("HttpInferxApi baselines, regression and cost", () => {
  const baselineBody = { name: "main", benchmark_id: "b1", created_at: "2026-12-22T09:00:00Z" };

  it("puts, lists and deletes baselines", async () => {
    let putBody: unknown = null;
    server.use(
      http.put(`${BASE}/v1/benchmarks/baselines/main`, async ({ request }) => {
        putBody = await request.json();
        return HttpResponse.json(baselineBody);
      }),
      http.get(`${BASE}/v1/benchmarks/baselines`, () => HttpResponse.json({ items: [baselineBody] })),
      http.delete(`${BASE}/v1/benchmarks/baselines/main`, () => new HttpResponse(null, { status: 204 })),
    );
    const saved = await api.putBaseline("main", "b1");
    expect(putBody).toEqual({ benchmark_id: "b1" });
    expect(saved).toEqual({ name: "main", benchmarkId: "b1", createdAt: new Date("2026-12-22T09:00:00Z") });
    expect(await api.listBaselines()).toEqual([saved]);
    await expect(api.deleteBaseline("main")).resolves.toBeUndefined();
  });

  it("maps a regression result and sends the query", async () => {
    let query = "";
    server.use(
      http.get(`${BASE}/v1/benchmarks/regression`, ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json({
          baseline_name: "main",
          baseline_id: "b1",
          candidate_id: "b2",
          tolerance_percent: 5,
          method: "m",
          confidence: 0.95,
          resamples: 2000,
          comparable: true,
          reasons: [],
          warnings: ["w"],
          metrics: [{ metric: "total_ms", direction: "lower", n_baseline: 20, n_candidate: 20, median_baseline: 100, median_candidate: 130, difference: 30, difference_percent: 30, interval_low: 20, interval_high: 40, verdict: "regression" }],
        });
      }),
    );
    const result = await api.checkRegression("main", "b2", 5);
    expect(query).toBe("?baseline=main&candidate=b2&tolerance_percent=5");
    expect(result.metrics[0]).toMatchObject({ metric: "total_ms", nBaseline: 20, medianCandidate: 130, differencePercent: 30, intervalLow: 20, verdict: "regression" });
    expect(result.warnings).toEqual(["w"]);
  });

  it("refuses a verdict it does not know", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/regression`, () => HttpResponse.json({ baseline_name: "m", baseline_id: "a", candidate_id: "b", method: "m", metrics: [{ metric: "total_ms", verdict: "great" }] })));
    await expect(api.checkRegression("m", "b", 5)).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("maps a cost result and sends the query", async () => {
    let query = "";
    server.use(
      http.get(`${BASE}/v1/benchmarks/cost`, ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json({ benchmark_id: "b1", estimate: true, hourly_price: 3.6, currency: "USD", n_observations: 5, mean_decode_tps: 100, mean_total_ms: 2000, cost_per_million_output_tokens: 10, cost_per_request: 0.002, assumptions: ["a"], environment: { device: "cpu" } });
      }),
    );
    const result = await api.estimateCost("b1", 3.6, "USD");
    expect(query).toBe("?benchmark_id=b1&hourly_price=3.6&currency=USD");
    expect(result).toMatchObject({ estimate: true, costPerMillionOutputTokens: 10, costPerRequest: 0.002, assumptions: ["a"], environment: { device: "cpu" } });
  });

  it("turns an error envelope into an ApiError", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/cost`, () => HttpResponse.json(errorBody("benchmark_not_completed", "only a completed benchmark can be used"), { status: 422 })));
    await expect(api.estimateCost("b1", 1, "USD")).rejects.toMatchObject({ code: "benchmark_not_completed", status: 422 });
  });
});

describe("HttpInferxApi precision matrix", () => {
  const body = {
    matrix_id: "m1",
    status: "completed",
    created_at: "2026-12-22T09:00:00Z",
    finished_at: "2026-12-22T09:05:00Z",
    error_code: null,
    prompt_sha256: "a".repeat(64),
    prompt_chars: 5,
    config: { max_new_tokens: 8 },
    variants: [
      { precision: "float32", status: "completed", resolved_dtype: "float32", benchmark_id: "b1", error_code: null, agreement: null, deterministic: true, speed: null },
      {
        precision: "int8_dynamic",
        status: "completed",
        resolved_dtype: "int8 dynamic (Linear layers), qnnpack",
        benchmark_id: "b2",
        error_code: null,
        agreement: { exact_match: false, common_prefix_tokens: 4, output_tokens: 16, reference_tokens: 16, position_agreement: 0.5 },
        deterministic: false,
        speed: [{ metric: "total_ms", direction: "lower", n_baseline: 5, n_candidate: 5, median_baseline: 100, median_candidate: 120, difference: 20, difference_percent: 20, interval_low: 15, interval_high: 25, verdict: "regression" }],
      },
      { precision: "float16", status: "failed", resolved_dtype: null, benchmark_id: null, error_code: "model_load_failed", agreement: null, deterministic: null, speed: null },
    ],
  };

  it("starts a matrix with the snake_case body and maps the result", async () => {
    let sent: unknown = null;
    server.use(
      http.post(`${BASE}/v1/benchmarks/matrix`, async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(body, { status: 202 });
      }),
    );
    const result = await api.startMatrix({ prompt: "hi", maxNewTokens: 8, warmupRuns: 1, measuredRuns: 5, precisions: ["int8_dynamic"] });
    expect(sent).toEqual({ prompt: "hi", max_new_tokens: 8, warmup_runs: 1, measured_runs: 5, precisions: ["int8_dynamic"] });
    expect(result.matrixId).toBe("m1");
    expect(result.finishedAt).toEqual(new Date("2026-12-22T09:05:00Z"));
    const [ref, int8, failed] = result.variants;
    expect(ref?.agreement).toBeNull();
    expect(int8?.agreement).toEqual({ exactMatch: false, commonPrefixTokens: 4, outputTokens: 16, referenceTokens: 16, positionAgreement: 0.5 });
    expect(int8?.deterministic).toBe(false);
    expect(int8?.speed?.[0]?.verdict).toBe("regression");
    expect(failed).toMatchObject({ status: "failed", errorCode: "model_load_failed", resolvedDtype: null, benchmarkId: null, speed: null });
  });

  it("gets and cancels a matrix by id", async () => {
    server.use(
      http.get(`${BASE}/v1/benchmarks/matrix/m1`, () => HttpResponse.json(body)),
      http.post(`${BASE}/v1/benchmarks/matrix/m1/cancel`, () => HttpResponse.json({ ...body, status: "cancelled", finished_at: null })),
    );
    expect((await api.getMatrix("m1")).status).toBe("completed");
    const cancelled = await api.cancelMatrix("m1");
    expect(cancelled.status).toBe("cancelled");
    expect(cancelled.finishedAt).toBeNull();
  });

  it("refuses a status or shape it does not know", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/matrix/m1`, () => HttpResponse.json({ ...body, status: "paused" })));
    await expect(api.getMatrix("m1")).rejects.toMatchObject({ code: "unexpected_response" });
    server.use(http.get(`${BASE}/v1/benchmarks/matrix/m1`, () => HttpResponse.json({ ...body, variants: "no" })));
    await expect(api.getMatrix("m1")).rejects.toMatchObject({ code: "unexpected_response" });
  });

  it("reads the engine's precisions from the model status", async () => {
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, engine: { ...modelBody.engine, precisions: ["float32", "bfloat16", 7] } })));
    expect((await api.getModelStatus()).engine?.precisions).toEqual(["float32", "bfloat16"]);
  });

  it("turns an error envelope into an ApiError", async () => {
    server.use(http.post(`${BASE}/v1/benchmarks/matrix`, () => HttpResponse.json(errorBody("matrix_unavailable", "needs a worker process"), { status: 422 })));
    await expect(api.startMatrix({ prompt: "x", maxNewTokens: 8, warmupRuns: 1, measuredRuns: 5, precisions: ["bfloat16"] })).rejects.toMatchObject({ code: "matrix_unavailable" });
  });
});

describe("HttpInferxApi matrix list, delete and report fields", () => {
  const variant = { precision: "float32", status: "completed", resolved_dtype: "float32", benchmark_id: "b1", error_code: null, agreement: null, deterministic: true, speed: null, medians: { ttft_ms: 1, tpot_ms: null, total_ms: 3, decode_tps: 4 }, lengths_differ: true };
  const body = { matrix_id: "m1", status: "completed", created_at: "2026-12-22T09:00:00Z", finished_at: null, error_code: null, prompt_sha256: "a", prompt_chars: 1, config: {}, variants: [variant] };

  it("lists matrices and maps medians and the length flag", async () => {
    server.use(http.get(`${BASE}/v1/benchmarks/matrix`, () => HttpResponse.json({ items: [body] })));
    const [first] = await api.listMatrices();
    expect(first?.variants[0]?.medians).toEqual({ ttft_ms: 1, tpot_ms: null, total_ms: 3, decode_tps: 4 });
    expect(first?.variants[0]?.lengthsDiffer).toBe(true);
  });

  it("deletes a matrix", async () => {
    let called = false;
    server.use(
      http.delete(`${BASE}/v1/benchmarks/matrix/m1`, () => {
        called = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await api.deleteMatrix("m1");
    expect(called).toBe(true);
  });
});
