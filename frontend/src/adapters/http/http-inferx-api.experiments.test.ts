import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../domain/api-error";
import type { ExperimentRequest } from "../../domain/experiment";
import { BASE, errorBody, experimentBody, experimentResultsBody, experimentRunBody } from "../../test/msw-handlers";
import { server } from "../../test/server";
import { HttpInferxApi } from "./http-inferx-api";

const api = new HttpInferxApi(BASE);
const evil = "<img src=x onerror=alert(1)>";
const sweepReq: ExperimentRequest = { name: "sweep-1", question: "Context cost?", kind: "context_sweep", prompt: null, sweepTargets: [16, 64], warmupRuns: 1, measuredRuns: 20, maxNewTokens: null };
const repeatReq: ExperimentRequest = { name: "rep", question: "Stable?", kind: "repeat", prompt: "hello world", sweepTargets: null, warmupRuns: 0, measuredRuns: 5, maxNewTokens: 8 };

describe("experiments", () => {
  it("sends the exact snake_case body per kind and maps the response", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post(`${BASE}/v1/experiments`, async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(experimentBody, { status: 201 });
      }),
    );
    const created = await api.createExperiment(sweepReq);
    await api.createExperiment(repeatReq);
    expect(bodies[0]).toEqual({ name: "sweep-1", question: "Context cost?", kind: "context_sweep", sweep_targets: [16, 64], warmup_runs: 1, measured_runs: 20 });
    expect(bodies[1]).toEqual({ name: "rep", question: "Stable?", kind: "repeat", prompt: "hello world", warmup_runs: 0, measured_runs: 5, max_new_tokens: 8 });
    expect(created).toMatchObject({ experimentId: "exp-1", kind: "context_sweep", sweepTargets: [16, 64], sweepFillerVersion: "sweep-filler-1", promptSha256: null, source: "live" });
    expect(created.createdAt).toBeInstanceOf(Date);
  });
  it("lists with limit and offset, deletes, and maps hostile text verbatim", async () => {
    let query = "";
    let deleted = "";
    server.use(
      http.get(`${BASE}/v1/experiments`, ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json({ items: [{ ...experimentBody, name: evil }], total: 1, limit: 50, offset: 0 });
      }),
      http.delete(`${BASE}/v1/experiments/:id`, ({ params }) => {
        deleted = String(params["id"]);
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const page = await api.listExperiments({ limit: 50, offset: 0 });
    expect(query).toBe("?limit=50&offset=0");
    expect(page.total).toBe(1);
    expect(page.items[0]?.name).toBe(evil);
    await api.deleteExperiment("exp 1");
    expect(deleted).toBe("exp 1");
  });
  it("starts a run with the prompt for repeat and an empty body for sweeps", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post(`${BASE}/v1/experiments/:id/runs`, async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(experimentRunBody, { status: 202 });
      }),
    );
    const run = await api.startExperimentRun("exp-1", "hello world");
    await api.startExperimentRun("exp-1", null);
    expect(bodies).toEqual([{ prompt: "hello world" }, {}]);
    expect(run).toMatchObject({ runId: "run-1", status: "running", pointsPlanned: 2, pointsDone: 1, finishedAt: null });
  });
  it("lists, gets and cancels runs; unknown status becomes unknown", async () => {
    let activeQuery = "";
    server.use(
      http.get(`${BASE}/v1/experiment-runs`, ({ request }) => {
        activeQuery = new URL(request.url).search;
        return HttpResponse.json({ items: [experimentRunBody] });
      }),
      http.get(`${BASE}/v1/experiments/:id/runs`, () => HttpResponse.json({ items: [experimentRunBody] })),
      http.get(`${BASE}/v1/experiment-runs/:id`, () => HttpResponse.json({ ...experimentRunBody, status: "weird" })),
      http.post(`${BASE}/v1/experiment-runs/:id/cancel`, () => HttpResponse.json({ ...experimentRunBody, status: "cancelled" })),
    );
    expect((await api.listActiveExperimentRuns())[0]?.runId).toBe("run-1");
    expect(activeQuery).toBe("?status=running");
    expect(await api.listExperimentRuns("exp-1")).toHaveLength(1);
    expect((await api.getExperimentRun("run-1")).status).toBe("unknown");
    expect((await api.cancelExperimentRun("run-1")).status).toBe("cancelled");
  });
  it("maps results with points, derived KV bytes and warnings", async () => {
    let query = "";
    server.use(
      http.get(`${BASE}/v1/experiments/:id/results`, ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json(experimentResultsBody);
      }),
    );
    const results = await api.getExperimentResults("exp-1", "run-1");
    expect(query).toBe("?run_id=run-1");
    await api.getExperimentResults("exp-1");
    expect(query).toBe("");
    expect(results.points).toHaveLength(2);
    expect(results.points[0]).toMatchObject({ pointIndex: 0, label: "16 tokens", targetPromptTokens: 16, earlyStopRuns: 0, kvCacheEstimateBytes: 1572864 });
    expect(results.points[1]?.kvCacheEstimateBytes).toBeNull();
    expect(results.points[0]?.benchmark.benchmarkId).toBe("bench-1");
    expect(results.warnings).toEqual(["2 of 20 runs stopped early at point 64 tokens"]);
    expect(results.run.status).toBe("completed");
  });
  it("ignores a KV estimate that is not marked derived", async () => {
    const body = { ...experimentResultsBody, points: [{ ...experimentResultsBody.points[0], kv_cache_estimate: { bytes: 5, provenance: "measured" } }] };
    server.use(http.get(`${BASE}/v1/experiments/:id/results`, () => HttpResponse.json(body)));
    expect((await api.getExperimentResults("exp-1")).points[0]?.kvCacheEstimateBytes).toBeNull();
  });
  it("rejects malformed bodies", async () => {
    server.use(
      http.get(`${BASE}/v1/experiments/:id/results`, () => HttpResponse.json({ nope: true })),
      http.get(`${BASE}/v1/experiments`, () => HttpResponse.json({ items: "x" })),
    );
    await expect(api.getExperimentResults("exp-1")).rejects.toMatchObject({ code: "unexpected_response" });
    await expect(api.listExperiments({ limit: 1, offset: 0 })).rejects.toMatchObject({ code: "unexpected_response" });
  });
  it("downloads reports with the server filename and text", async () => {
    let query = "";
    server.use(
      http.get(`${BASE}/v1/experiments/:id/report`, ({ request }) => {
        query = new URL(request.url).search;
        return new HttpResponse("# Report", { headers: { "Content-Type": "text/markdown", "Content-Disposition": 'attachment; filename="experiment-exp-1.md"' } });
      }),
    );
    const md = await api.exportExperimentReport("exp-1", "md", "run-1");
    expect(query).toBe("?format=md&run_id=run-1");
    expect(md).toEqual({ filename: "experiment-exp-1.md", mime: "text/markdown", content: "# Report" });
    server.use(http.get(`${BASE}/v1/experiments/:id/report`, () => new HttpResponse("<html></html>", { headers: { "Content-Type": "text/html" } })));
    expect(await api.exportExperimentReport("exp-1", "html")).toEqual({ filename: "experiment-exp-1.html", mime: "text/html", content: "<html></html>" });
  });
  it.each([
    [422, "prompt_hash_mismatch"],
    [404, "experiment_not_found"],
    [409, "experiment_running"],
    [429, "overloaded"],
  ])("maps %i %s to ApiError with the request ID", async (status, code) => {
    server.use(
      http.post(`${BASE}/v1/experiments/:id/runs`, () => HttpResponse.json(errorBody(code, "msg", "rid-9"), { status })),
      http.delete(`${BASE}/v1/experiments/:id`, () => HttpResponse.json(errorBody(code, "msg", "rid-9"), { status })),
    );
    const err = await api.startExperimentRun("exp-1", null).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ code, status, requestId: "rid-9" });
    await expect(api.deleteExperiment("exp-1")).rejects.toMatchObject({ code, status });
  });
});
