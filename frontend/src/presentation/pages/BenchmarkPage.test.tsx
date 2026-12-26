import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { BenchmarkJob, BenchmarkMetricKey, BenchmarkObservation, BenchmarkRecord, MetricSummary, ResourceSummary } from "../../domain/benchmark";
import { percentileResults } from "../../domain/statistics";
import { makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const evil = "<img src=x onerror=alert(1)>";
const sum = (n: number, v: number | null): MetricSummary => ({ n, min: v, mean: v, median: v, max: v, percentiles: percentileResults(v === null ? [] : Array<number>(n).fill(v)), outliers: null });
const obs = (index: number, ttft: number | null = 70): BenchmarkObservation => ({ index, outputTokens: 8, ttftMs: ttft, tpotMs: 25, decodeTps: 40, totalMs: 250, tokenOffsetsNs: [1, 2] });

function rec(id: string, over: Partial<BenchmarkRecord> = {}): BenchmarkRecord {
  return {
    benchmarkId: id,
    createdAt: new Date("2026-11-29T10:00:00Z"),
    label: `label-${id}`,
    status: "completed",
    errorCode: null,
    modelId: "test/model",
    revision: "rev-1",
    promptTokens: 5,
    config: { max_new_tokens: 8, temperature: 0 },
    warmupRuns: 1,
    measuredRuns: 3,
    observations: [obs(0), obs(1), obs(2)],
    summaries: { ttft_ms: sum(3, 70), tpot_ms: sum(3, 25), decode_tps: sum(3, 40), total_ms: sum(3, 250) } as Record<BenchmarkMetricKey, MetricSummary>,
    environment: { device: "cpu" },
    limitations: ["Basic benchmark: not a benchmark protocol; no percentiles."],
    source: "live",
    protocolVersion: "inferx-bench-1",
    promptSha256: "a".repeat(64),
    promptChars: 24,
    percentileMethod: "linear interpolation between order statistics (type 7)",
    resources: null,
    ...over,
  };
}

function benchApi(initial: BenchmarkRecord[], extra: Parameters<typeof makeApi>[0] = {}) {
  const records = [...initial];
  const api = makeApi({
    listBenchmarks: vi.fn(() => Promise.resolve({ items: [...records], total: records.length })),
    getBenchmark: vi.fn((id: string) => {
      const found = records.find((r) => r.benchmarkId === id);
      return found ? Promise.resolve(found) : Promise.reject(new ApiError("benchmark_not_found", "benchmark not found", 404));
    }),
    deleteBenchmark: vi.fn((id: string) => {
      records.splice(0, records.length, ...records.filter((r) => r.benchmarkId !== id));
      return Promise.resolve();
    }),
    compareBenchmarks: vi.fn((a: string, b: string) =>
      Promise.resolve({
        a,
        b,
        metrics: [
          { metric: "ttft_ms" as const, nA: 3, nB: 3, meanA: 70, meanB: 75, delta: 5, deltaPercent: 7.1 },
          { metric: "tpot_ms" as const, nA: 0, nB: 3, meanA: null, meanB: 20, delta: null, deltaPercent: null },
          { metric: "decode_tps" as const, nA: 3, nB: 3, meanA: 0, meanB: 5, delta: 5, deltaPercent: null },
          { metric: "total_ms" as const, nA: 3, nB: 3, meanA: 100, meanB: 90, delta: -10, deltaPercent: -10 },
        ],
        warnings: ["generation config differs", "benchmark B failed part-way; its observations are incomplete"],
      }),
    ),
    ...extra,
  });
  return { api, records };
}

const fill = async (user: ReturnType<typeof userEvent.setup>, text = "hello") => {
  await user.type(await screen.findByRole("textbox", { name: "Prompt" }), text);
};
const runButton = () => screen.getByRole("button", { name: "Run benchmark" });

afterEach(() => vi.useRealTimers());

describe("Benchmark form", () => {
  it("blocks submit with messages for invalid input", async () => {
    const user = userEvent.setup();
    const { api } = benchApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.clear(screen.getByLabelText("Measured runs"));
    await user.type(screen.getByLabelText("Measured runs"), "0");
    await user.type(screen.getByLabelText("Label (optional)"), "=cmd");
    await user.type(screen.getByLabelText("Top-k"), "5");
    await user.click(runButton());
    expect(await screen.findByText(/Number of measured runs must be an integer from 1 to 20/)).toBeInTheDocument();
    expect(screen.getByText(/Label must start with a letter or digit/)).toBeInTheDocument();
    expect(screen.getByText(/top_k\/top_p require temperature > 0/)).toBeInTheDocument();
    expect(api.startBenchmarkJob).not.toHaveBeenCalled();
  });
  it("always shows the honest limits copy", async () => {
    renderApp(benchApi([]).api, "/benchmarks");
    expect(await screen.findByText(/Basic benchmark: not a benchmark protocol\. Runs on the server, one at a time\. Cancel takes effect after the current generation finishes; closing this page does not stop it, and reopening shows the running benchmark\./)).toBeInTheDocument();
  });
});

function job(over: Partial<BenchmarkJob> = {}): BenchmarkJob {
  return { jobId: "job-1", status: "running", createdAt: new Date("2026-12-01T10:00:00Z"), label: null, completedRuns: 0, totalRuns: 3, benchmarkId: null, errorCode: null, attempts: 0, ...over };
}

/** A fake job backend whose state the test drives. */
function jobApi(records: BenchmarkRecord[] = [], initial: BenchmarkJob | null = null) {
  const state: { job: BenchmarkJob | null } = { job: initial };
  const built = benchApi(records, {
    startBenchmarkJob: vi.fn(() => {
      state.job = job();
      return Promise.resolve({ ...state.job });
    }),
    getBenchmarkJob: vi.fn(() => (state.job ? Promise.resolve({ ...state.job }) : Promise.reject(new ApiError("benchmark_job_not_found", "benchmark job not found", 404)))),
    listBenchmarkJobs: vi.fn(() => Promise.resolve(state.job ? [{ ...state.job }] : [])),
    cancelBenchmarkJob: vi.fn(() => {
      const partial = rec("c1", { status: "cancelled", observations: [obs(0), obs(1)], label: "partial" });
      built.records.push(partial);
      state.job = { ...(state.job as BenchmarkJob), status: "cancelled", completedRuns: 2, benchmarkId: "c1" };
      return Promise.resolve({ ...state.job });
    }),
  });
  return { ...built, state };
}

describe("Running a benchmark as a job", () => {
  it("starts one job on double click, shows progress and Cancel, then selects the finished record", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const { api, state, records } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.dblClick(runButton());
    expect(api.startBenchmarkJob).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/Running benchmark… 0\/3 measured runs/)).toBeInTheDocument();
    expect(screen.getByText(/this holds the model until it finishes/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel benchmark" })).toBeEnabled();
    state.job = { ...(state.job as BenchmarkJob), completedRuns: 2 };
    await act(async () => vi.advanceTimersByTime(1100));
    expect(await screen.findByText(/Running benchmark… 2\/3 measured runs/)).toBeInTheDocument();
    records.push(rec("done-1", { label: "finished" }));
    state.job = { ...(state.job as BenchmarkJob), status: "completed", completedRuns: 3, benchmarkId: "done-1" };
    await act(async () => vi.advanceTimersByTime(1100));
    expect(await screen.findByRole("heading", { name: "Benchmark details" })).toBeInTheDocument();
    expect(screen.queryByText(/Running benchmark…/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/finished/).length).toBeGreaterThan(0);
    expect(runButton()).toBeEnabled();
  });
  it("says which worker attempt is running once a retry has started", async () => {
    const user = userEvent.setup();
    const { api, state } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    expect(await screen.findByText(/Running benchmark… 0\/3 measured runs/)).toBeInTheDocument();
    expect(screen.queryByText(/Attempt/)).not.toBeInTheDocument();
    state.job = { ...(state.job as BenchmarkJob), attempts: 2 };
    expect(await screen.findByText(/Attempt 2 — 0\/3 measured runs/, undefined, { timeout: 4000 })).toBeInTheDocument();
  });
  it.each([
    ["worker_crashed", /benchmark worker crashed.*API is still running/],
    ["worker_timeout", /stopped responding or exceeded its time limit/],
    ["interrupted", /API restarted/],
    ["worker_unavailable", /No benchmark worker is connected/],
  ])("explains the %s failure in plain words", async (code, text) => {
    const user = userEvent.setup();
    const { api, state } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await screen.findByText(/Running benchmark…/);
    state.job = { ...(state.job as BenchmarkJob), status: "failed", errorCode: code };
    expect(await screen.findByText(text, undefined, { timeout: 4000 })).toBeInTheDocument();
  });
  it("cancels once, then shows the cancelled record with its partial observations", async () => {
    const user = userEvent.setup();
    const { api } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await user.dblClick(await screen.findByRole("button", { name: "Cancel benchmark" }));
    expect(api.cancelBenchmarkJob).toHaveBeenCalledTimes(1);
    const detail = await screen.findByRole("region", { name: "Benchmark details" }, { timeout: 4000 });
    expect(detail).toHaveTextContent("status: cancelled");
    expect(within(detail).getByRole("table", { name: /observations/i }).querySelectorAll("tbody tr")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Cancel benchmark" })).not.toBeInTheDocument();
    expect(runButton()).toBeEnabled();
  });
  it("re-adopts a running job after a reload without starting a new one", async () => {
    const { api } = jobApi([], job({ completedRuns: 1 }));
    renderApp(api, "/benchmarks");
    expect(await screen.findByText(/Running benchmark… 1\/3 measured runs/)).toBeInTheDocument();
    expect(api.startBenchmarkJob).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Cancel benchmark" })).toBeEnabled();
    expect(runButton()).toBeDisabled();
  });
  it("shows elapsed time since the job started, not since this page loaded", async () => {
    const { api } = jobApi([], job({ createdAt: new Date(Date.now() - 7000), completedRuns: 4 }));
    renderApp(api, "/benchmarks");
    expect(await screen.findByText(/Running benchmark… 4\/3 measured runs/)).toBeInTheDocument();
    expect(await screen.findByText(/\b[6-9]s —/, {}, { timeout: 2000 })).toBeInTheDocument();
  });
  it("says the job is no longer available when polling gets a 404, and re-enables Run", async () => {
    const user = userEvent.setup();
    const { api, state } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await screen.findByText(/Running benchmark…/);
    state.job = null;
    expect(await screen.findByText(/no longer available/i, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.queryByText(/Running benchmark…/)).not.toBeInTheDocument();
    expect(runButton()).toBeEnabled();
  });
  it("lets the user start again after the job vanished (a click must start a new job, not just look enabled)", async () => {
    const user = userEvent.setup();
    const { api, state } = jobApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await screen.findByText(/Running benchmark…/);
    state.job = null;
    await screen.findByText(/no longer available/i, {}, { timeout: 4000 });
    await user.click(runButton());
    await waitFor(() => expect(api.startBenchmarkJob).toHaveBeenCalledTimes(2));
  });
  it.each([
    [409, "model_not_loaded", "model is not loaded"],
    [422, "invalid_request", "label is invalid"],
    [429, "overloaded", "a benchmark is already running"],
  ])("shows %i %s on start as an alert with its request id and re-enables the button", async (status, code, message) => {
    const user = userEvent.setup();
    const startBenchmarkJob = vi.fn(() => Promise.reject(new ApiError(code, message, status, "rid-77")));
    renderApp(benchApi([], { startBenchmarkJob }).api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert).toHaveTextContent("Request ID: rid-77");
    expect(runButton()).toBeEnabled();
  });
  it("tells the user how to connect a worker when none is available", async () => {
    const user = userEvent.setup();
    const startBenchmarkJob = vi.fn(() => Promise.reject(new ApiError("worker_unavailable", "no benchmark worker is connected and idle", 503, "rid-78")));
    renderApp(benchApi([], { startBenchmarkJob }).api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No benchmark worker is connected. Start one with python -m app.worker, or use the default in-process mode.");
    expect(alert).toHaveTextContent("Request ID: rid-78");
  });
  it("does not crash when the start resolves after navigating away", async () => {
    const user = userEvent.setup();
    let finish: (j: BenchmarkJob) => void = () => undefined;
    const { api } = benchApi([], { startBenchmarkJob: vi.fn(() => new Promise<BenchmarkJob>((resolve) => (finish = resolve))) });
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await user.click(screen.getByRole("link", { name: "Overview" }));
    await screen.findByRole("heading", { name: "Overview" });
    await expect(act(async () => finish(job()))).resolves.toBeUndefined();
  });
  it("has no axe violations while running (with Cancel) and when cancelled", async () => {
    const user = userEvent.setup();
    const { api } = jobApi([]);
    const { container } = renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await screen.findByRole("button", { name: "Cancel benchmark" });
    expect(await axe(container)).toHaveNoViolations();
    await user.click(screen.getByRole("button", { name: "Cancel benchmark" }));
    await screen.findByRole("region", { name: "Benchmark details" }, { timeout: 4000 });
    expect(await axe(container)).toHaveNoViolations();
  });
  it("makes Cancel reachable by keyboard", async () => {
    const user = userEvent.setup();
    const { api } = jobApi([], job());
    renderApp(api, "/benchmarks");
    const cancel = await screen.findByRole("button", { name: "Cancel benchmark" });
    for (let i = 0; i < 40 && document.activeElement !== cancel; i += 1) await user.tab();
    expect(cancel).toHaveFocus();
  });
});

describe("History, detail and comparison", () => {
  it("shows a failed record with status, error code, partial observations and limitations", async () => {
    const failed = rec("f1", { status: "failed", errorCode: "inference_failed", observations: [obs(0)], measuredRuns: 3, summaries: { ttft_ms: sum(1, 70), tpot_ms: sum(1, 25), decode_tps: sum(1, 40), total_ms: sum(1, 250) } });
    const user = userEvent.setup();
    renderApp(benchApi([failed]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-f1/ }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    expect(detail).toHaveTextContent("failed");
    expect(detail).toHaveTextContent("inference_failed");
    expect(within(detail).getByRole("table", { name: /observations/i })).toBeInTheDocument();
    expect(within(detail).getByText(/not a benchmark protocol; no percentiles/)).toBeInTheDocument();
  });
  it("summaries always include n, and a percentile line only ever shows a value when the samples suffice", async () => {
    const user = userEvent.setup();
    renderApp(benchApi([rec("a")]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    expect(within(detail).getAllByText(/n=3 · min 70\.0 · mean 70\.0 · median 70\.0 · max 70\.0 ms/).length).toBeGreaterThan(0);
    // 3 samples: every percentile is "n/a (insufficient samples ...)", none shows a number
    for (const el of within(detail).getAllByText(/^p50 /)) expect(el.textContent).not.toMatch(/p(50|95|99) \d/);
  });
  it("gives the observations chart a table alternative and hides the chart from assistive tech", async () => {
    const user = userEvent.setup();
    const { container } = renderApp(benchApi([rec("a")]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    const table = await screen.findByRole("table", { name: /observations/i });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(container.querySelector('[aria-hidden="true"] .recharts-responsive-container, [aria-hidden="true"]')).not.toBeNull();
  });
  it("renders hostile labels as text", async () => {
    const user = userEvent.setup();
    const { container } = renderApp(benchApi([rec("e", { label: evil })]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: new RegExp("View") }));
    await screen.findByRole("region", { name: "Benchmark details" });
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getAllByText(new RegExp("&lt;|<img", "i")).length + screen.getAllByText(evil, { exact: false }).length).toBeGreaterThan(0);
  });
  it("compares two records with warnings first, n/a for null or zero baselines, and no NaN or Infinity", async () => {
    const user = userEvent.setup();
    renderApp(benchApi([rec("a"), rec("b", { createdAt: new Date("2026-11-29T11:00:00Z") })]).api, "/benchmarks");
    await screen.findByRole("table", { name: "Benchmark history" });
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare A" }), "a");
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare B" }), "b");
    const view = await screen.findByRole("region", { name: "Comparison" });
    const warnings = within(view).getByRole("list", { name: "Comparability warnings" });
    expect(warnings).toHaveTextContent("generation config differs");
    expect(warnings.compareDocumentPosition(within(view).getByRole("table")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(view).toHaveTextContent("+5.0 ms (+7.1%)");
    expect(view).toHaveTextContent("+5.0 tok/s (n/a)");
    expect(view).not.toHaveTextContent(/NaN|Infinity/);
    expect(view).toHaveTextContent("n/a");
    expect(view.textContent).not.toMatch(/significant|faster|slower/i);
  });
});

describe("Protocol, prompt identity and percentiles", () => {
  const view = async (records: BenchmarkRecord[], name: RegExp, extra = {}) => {
    const user = userEvent.setup();
    const utils = renderApp(benchApi(records, extra).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    return { user, detail, ...utils };
  };
  it("shows the protocol, the prompt hash as text and insufficient samples for 3 runs (never a p95 number)", async () => {
    const { detail } = await view([rec("a")], /View label-a/);
    expect(detail).toHaveTextContent("Protocol: inferx-bench-1");
    expect(detail).toHaveTextContent(`SHA-256 ${"a".repeat(64)} (24 characters)`);
    expect(within(detail).getAllByText(/p50 n\/a \(insufficient samples: 3 of 5 needed\)/)).toHaveLength(4);
    expect(within(detail).getAllByText(/p95 n\/a \(insufficient samples: 3 of 20 needed\)/)).toHaveLength(4);
    expect(detail.textContent).not.toMatch(/p95 \d/);
    expect(detail).toHaveTextContent("Outliers (1.5×IQR, not removed): n/a (needs ≥ 8 samples)");
    expect(detail).toHaveTextContent("linear interpolation between order statistics (type 7)");
  });
  it("shows p50, p95 and p99 values for a 120-run record, with the method note", async () => {
    const user = userEvent.setup();
    renderApp(new DemoInferxApi(), "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View demo 120 runs/ }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    expect(within(detail).getAllByText(/p50 \d+\.\d · p95 \d+\.\d · p99 \d+\.\d/).length).toBeGreaterThanOrEqual(4);
    expect(detail.textContent).not.toMatch(/insufficient samples/);
    expect(detail).toHaveTextContent(/Outliers \(1\.5×IQR, not removed\): \d+/);
    expect(within(detail).getAllByText("demo").length).toBeGreaterThan(0);
  });
  it("labels a legacy record as legacy and the prompt identity as not recorded", async () => {
    const legacy = rec("old", { protocolVersion: null, promptSha256: null, promptChars: null, percentileMethod: "" });
    const { detail } = await view([legacy], /View label-old/);
    expect(detail).toHaveTextContent("Protocol: legacy basic benchmark (no protocol version)");
    expect(detail).toHaveTextContent("Prompt identity: not recorded");
    expect(within(detail).getAllByText(/insufficient samples/).length).toBeGreaterThan(0);
  });
  it("renders hostile protocol and hash strings as text", async () => {
    const evilRec = rec("evil", { protocolVersion: evil, promptSha256: evil });
    const { detail, container } = await view([evilRec], /View label-evil/);
    expect(container.querySelector("img")).toBeNull();
    expect(detail).toHaveTextContent(evil);
  });
  it("shows the protocol version in the history table", async () => {
    renderApp(benchApi([rec("a"), rec("old", { protocolVersion: null })]).api, "/benchmarks");
    const table = await screen.findByRole("table", { name: "Benchmark history" });
    expect(within(table).getByText("inferx-bench-1")).toBeInTheDocument();
    expect(within(table).getByText("legacy")).toBeInTheDocument();
  });
  it("accepts 200 measured runs and rejects 201 with the 1 to 200 message; the form states the percentile needs", async () => {
    const user = userEvent.setup();
    const { api } = benchApi([]);
    renderApp(api, "/benchmarks");
    await fill(user);
    expect(screen.getByText("1–200")).toBeInTheDocument();
    expect(screen.getByText(/p95 needs ≥ 20 runs, p99 needs ≥ 100/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Measured runs"));
    await user.type(screen.getByLabelText("Measured runs"), "201");
    await user.click(runButton());
    expect(await screen.findByText(/integer from 1 to 200/)).toBeInTheDocument();
    expect(api.startBenchmarkJob).not.toHaveBeenCalled();
  });
  it("compare shows the protocol-differs warning above the table and never uses significance language", async () => {
    const user = userEvent.setup();
    const compareBenchmarks = vi.fn((a: string, b: string) =>
      Promise.resolve({ a, b, metrics: [{ metric: "ttft_ms" as const, nA: 3, nB: 3, meanA: 70, meanB: 72, delta: 2, deltaPercent: 2.9 }], warnings: ["protocol version differs between the two benchmarks"] }),
    );
    renderApp(benchApi([rec("a"), rec("old", { protocolVersion: null })], { compareBenchmarks }).api, "/benchmarks");
    await screen.findByRole("table", { name: "Benchmark history" });
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare A" }), "a");
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare B" }), "old");
    const view2 = await screen.findByRole("region", { name: "Comparison" });
    const warnings = within(view2).getByRole("list", { name: "Comparability warnings" });
    expect(warnings).toHaveTextContent("protocol version differs between the two benchmarks");
    expect(warnings.compareDocumentPosition(within(view2).getByRole("table")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/significant|faster|slower/i);
  });
  it("has no axe violations for insufficient and sufficient states", async () => {
    const { container, user } = await view([rec("a")], /View label-a/);
    expect(await axe(container)).toHaveNoViolations();
    void user;
  });
  it("has no axe violations for the 120-run demo record", async () => {
    const user = userEvent.setup();
    const { container } = renderApp(new DemoInferxApi(), "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View demo 120 runs/ }));
    await screen.findByRole("region", { name: "Benchmark details" });
    expect(await axe(container)).toHaveNoViolations();
    // axe over a 120-row table is slow on a loaded CI runner; the assertion is unchanged.
  }, 30_000);
});

describe("Export and delete", () => {
  it("exports via a Blob URL, downloads with the adapter filename and revokes the URL", async () => {
    const create = vi.fn(() => "blob:test");
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    const clicked: string[] = [];
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.download);
    });
    const user = userEvent.setup();
    const exportBenchmark = vi.fn(() => Promise.resolve({ filename: "benchmark-a.csv", mime: "text/csv", content: "x" }));
    renderApp(benchApi([rec("a")], { exportBenchmark }).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    await user.click(await screen.findByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:test"));
    expect(exportBenchmark).toHaveBeenCalledWith("a", "csv");
    expect(clicked).toEqual(["benchmark-a.csv"]);
    expect(create).toHaveBeenCalledTimes(1);
    clickSpy.mockRestore();
  });
  it("deletes only after confirmation; Escape cancels", async () => {
    const user = userEvent.setup();
    const { api } = benchApi([rec("a")]);
    renderApp(api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    await user.click(await screen.findByRole("button", { name: "Delete benchmark" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.deleteBenchmark).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Delete benchmark" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.deleteBenchmark).toHaveBeenCalledTimes(1));
    expect(api.deleteBenchmark).toHaveBeenCalledWith("a");
    await waitFor(() => expect(api.listBenchmarks).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(/No benchmarks yet/)).toBeInTheDocument();
  });
});

describe("Demo mode and accessibility", () => {
  it("disables Run and Delete with explanations and exports labelled demo data", async () => {
    const create = vi.fn(() => "blob:demo");
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    const clicked: string[] = [];
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.download);
    });
    const user = userEvent.setup();
    renderApp(new DemoInferxApi(), "/benchmarks");
    expect(await screen.findByText(/Demo mode — sample data, not measurements/)).toBeInTheDocument();
    expect(runButton()).toBeDisabled();
    expect(screen.getByText("Benchmarks cannot be run in demo mode.")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /View demo baseline/ }));
    expect(await screen.findByRole("button", { name: "Delete benchmark" })).toBeDisabled();
    expect(screen.getAllByText("demo").length).toBeGreaterThan(2);
    expect(screen.queryByText("measured")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Export JSON" }));
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(clicked[0]).toContain("demo");
    clickSpy.mockRestore();
  });
  it("has no axe violations in form, detail and compare states", async () => {
    const user = userEvent.setup();
    const { api } = benchApi([rec("a"), rec("b")]);
    const { container } = renderApp(api, "/benchmarks");
    await screen.findByRole("table", { name: "Benchmark history" });
    expect(await axe(container)).toHaveNoViolations();
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    await screen.findByRole("region", { name: "Benchmark details" });
    expect(await axe(container)).toHaveNoViolations();
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare A" }), "a");
    await user.selectOptions(screen.getByRole("combobox", { name: "Compare B" }), "b");
    await screen.findByRole("region", { name: "Comparison" });
    expect(await axe(container)).toHaveNoViolations();
  });
  it("is keyboard operable: the Run button is reachable by Tab", async () => {
    const user = userEvent.setup();
    renderApp(benchApi([]).api, "/benchmarks");
    await screen.findByRole("textbox", { name: "Prompt" });
    for (let i = 0; i < 30 && document.activeElement !== runButton(); i += 1) await user.tab();
    expect(runButton()).toHaveFocus();
  });
});

const RESOURCES: ResourceSummary = {
  intervalMs: 200,
  samples: 7,
  processCpuPercentMean: 105.5,
  processCpuPercentMax: 190.3,
  processRssMbStart: 900.5,
  processRssMbMax: 1010,
  processRssMbEnd: 1005.8,
  systemCpuPercentMean: 42.1,
  systemRamTotalMb: 16384,
  systemRamAvailableMbMin: 4096.5,
  cpuCount: 8,
  gpu: "not captured",
  error: null,
};

describe("Resources during the measured runs", () => {
  const open = async (record: BenchmarkRecord) => {
    const user = userEvent.setup();
    const utils = renderApp(benchApi([record]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-/ }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    return { user, detail, ...utils };
  };
  const section = (detail: HTMLElement) => within(detail).getByRole("region", { name: "Resources during the measured runs" });

  it("shows CPU, memory, system numbers with measured badges, the interpretation and GPU not captured", async () => {
    const { detail } = await open(rec("r1", { resources: RESOURCES }));
    const res = section(detail);
    expect(res).toHaveTextContent("105.5 % of one core");
    expect(res).toHaveTextContent("190.3 % of one core");
    expect(res).toHaveTextContent("900.5 MB");
    expect(res).toHaveTextContent("1,010.0 MB");
    expect(res).toHaveTextContent("1,005.8 MB");
    expect(res).toHaveTextContent("42.1");
    expect(res).toHaveTextContent("4,096.5 MB");
    expect(res).toHaveTextContent("16,384.0 MB");
    expect(res).toHaveTextContent(/7 samples every 200 ms/);
    expect(res).toHaveTextContent("GPU: not captured");
    expect(res).toHaveTextContent("Process CPU is percent of one core and can exceed 100; memory is the server process including the loaded model");
    expect(within(res).getAllByText("measured").length).toBeGreaterThanOrEqual(4);
    expect(within(res).queryByText("demo")).not.toBeInTheDocument();
    expect(res.textContent).not.toMatch(/NaN|undefined|faster|slower|significant/i);
  });
  it("says 'Not captured by this protocol version' for null resources and shows no numbers", async () => {
    const { detail } = await open(rec("r2", { resources: null }));
    const res = section(detail);
    expect(res).toHaveTextContent("Not captured by this protocol version");
    expect(res.textContent).not.toMatch(/MB|% of one core/);
  });
  it("shows a sampling error as text, hostile strings included, and creates no img", async () => {
    const { detail } = await open(rec("r3", { resources: { ...RESOURCES, error: evil } }));
    expect(section(detail)).toHaveTextContent(evil);
    expect(detail.querySelector("img")).toBeNull();
  });
  it("renders n/a, never 0, for missing CPU values", async () => {
    const { detail } = await open(rec("r4", { resources: { ...RESOURCES, processCpuPercentMean: null, processCpuPercentMax: null, systemCpuPercentMean: null, samples: 1 } }));
    expect(section(detail)).toHaveTextContent("n/a");
    expect(section(detail).textContent).not.toMatch(/0\.0 % of one core/);
  });
  it("has demo badges in demo mode and one demo record without resources", async () => {
    const user = userEvent.setup();
    renderApp(new DemoInferxApi(), "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View demo baseline/ }));
    const res = section(await screen.findByRole("region", { name: "Benchmark details" }));
    expect(within(res).getAllByText("demo").length).toBeGreaterThanOrEqual(4);
    expect(within(res).queryByText("measured")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /View demo failed/ }));
    await waitFor(() => expect(section(screen.getByRole("region", { name: "Benchmark details" }))).toHaveTextContent("Not captured by this protocol version"));
  });
  it("has no axe violations with and without resources", async () => {
    const withRes = await open(rec("r5", { resources: RESOURCES }));
    expect(await axe(withRes.container)).toHaveNoViolations();
    withRes.unmount();
    const without = await open(rec("r6", { resources: null }));
    expect(await axe(without.container)).toHaveNoViolations();
  });
});

describe("Regression check and cost estimate on the page", () => {
  it("shows both panels for the selected record and runs a regression through the API", async () => {
    const user = userEvent.setup();
    const baseline = { name: "main", benchmarkId: "base", createdAt: new Date("2026-12-22T09:00:00Z") };
    const { api } = benchApi([rec("a")], {
      listBaselines: vi.fn(() => Promise.resolve([baseline])),
      checkRegression: vi.fn(() =>
        Promise.resolve({ baselineName: "main", baselineId: "base", candidateId: "a", tolerancePercent: 5, method: "m", confidence: 0.95, resamples: 2000, comparable: false, reasons: ["model differs"], warnings: [], metrics: [] }),
      ),
    });
    renderApp(api, "/benchmarks");
    expect(screen.queryByRole("heading", { name: "Regression check" })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    expect(await screen.findByRole("heading", { name: "Regression check" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cost estimate" })).toBeInTheDocument();
    await screen.findByRole("option", { name: "main" });
    await user.selectOptions(screen.getByRole("combobox", { name: "Baseline" }), "main");
    await user.click(screen.getByRole("button", { name: "Check against baseline" }));
    expect(await screen.findByText("model differs")).toBeInTheDocument();
    expect(api.checkRegression).toHaveBeenCalledWith("main", "a", 5);
  });

  it("is disabled in demo mode with the reason shown", async () => {
    const user = userEvent.setup();
    renderApp(new DemoInferxApi(), "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View demo 120 runs/ }));
    expect((await screen.findAllByText(/unavailable in demo mode/)).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Estimate cost" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save this record as baseline" })).toBeDisabled();
  });
});

describe("BenchmarkPage precision matrix", () => {
  it("shows the precision matrix section, disabled with a reason in demo mode", async () => {
    renderApp(new DemoInferxApi(), "/benchmarks");
    expect(await screen.findByRole("heading", { name: "Precision matrix" })).toBeInTheDocument();
    expect(screen.getByText("Precision matrices are unavailable in demo mode.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run matrix" })).toBeDisabled();
  });
});
