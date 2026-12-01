import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { BenchmarkMetricKey, BenchmarkObservation, BenchmarkRecord, MetricSummary } from "../../domain/benchmark";
import { makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const evil = "<img src=x onerror=alert(1)>";
const sum = (n: number, v: number | null): MetricSummary => ({ n, min: v, mean: v, median: v, max: v });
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
    expect(api.runBenchmark).not.toHaveBeenCalled();
  });
  it("always shows the honest limits copy", async () => {
    renderApp(benchApi([]).api, "/benchmarks");
    expect(await screen.findByText(/Basic benchmark: not a benchmark protocol\. Runs on the server, one at a time; closing this page or pressing Stop does not cancel a running benchmark\./)).toBeInTheDocument();
  });
});

describe("Running a benchmark", () => {
  it("sends one request on double click, shows elapsed time, then selects the new record", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let finish: (r: BenchmarkRecord) => void = () => undefined;
    const { api, records } = benchApi([], {
      runBenchmark: vi.fn(() => new Promise<BenchmarkRecord>((resolve) => (finish = resolve))),
    });
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.dblClick(runButton());
    expect(api.runBenchmark).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/Running benchmark…/)).toBeInTheDocument();
    expect(screen.getByText(/this holds the model until it finishes/)).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(3000));
    await waitFor(() => expect(screen.getByText(/Running benchmark… [3-4]s/)).toBeInTheDocument());
    const done = rec("new-1", { label: "just-run" });
    records.push(done);
    await act(async () => finish(done));
    expect(await screen.findByRole("heading", { name: "Benchmark details" })).toBeInTheDocument();
    expect(screen.queryByText(/Running benchmark…/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/just-run/).length).toBeGreaterThan(0);
    expect(runButton()).toBeEnabled();
  });
  it.each([
    [409, "model_not_loaded", "model is not loaded"],
    [422, "invalid_request", "label is invalid"],
    [429, "overloaded", "all slots busy"],
  ])("shows %i %s as an alert with its request id and re-enables the button", async (status, code, message) => {
    const user = userEvent.setup();
    const runBenchmark = vi.fn(() => Promise.reject(new ApiError(code, message, status, "rid-77")));
    renderApp(benchApi([], { runBenchmark }).api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert).toHaveTextContent("Request ID: rid-77");
    expect(runButton()).toBeEnabled();
  });
  it("does not crash when the request resolves after navigating away", async () => {
    const user = userEvent.setup();
    let finish: (r: BenchmarkRecord) => void = () => undefined;
    const { api } = benchApi([], { runBenchmark: vi.fn(() => new Promise<BenchmarkRecord>((resolve) => (finish = resolve))) });
    renderApp(api, "/benchmarks");
    await fill(user);
    await user.click(runButton());
    await screen.findByText(/Running benchmark…/);
    await user.click(screen.getByRole("link", { name: "Overview" }));
    await screen.findByRole("heading", { name: "Overview" });
    await expect(act(async () => finish(rec("late")))).resolves.toBeUndefined();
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
  it("summaries always include n and no percentile labels exist outside limitations", async () => {
    const user = userEvent.setup();
    renderApp(benchApi([rec("a")]).api, "/benchmarks");
    await user.click(await screen.findByRole("button", { name: /View label-a/ }));
    const detail = await screen.findByRole("region", { name: "Benchmark details" });
    expect(within(detail).getAllByText(/n=3 · min 70\.0 · mean 70\.0 · median 70\.0 · max 70\.0 ms/).length).toBeGreaterThan(0);
    const limitations = within(detail).getByRole("list", { name: "Limitations" });
    for (const el of screen.queryAllByText(/percentile/i)) expect(limitations.contains(el)).toBe(true);
    expect(screen.queryByText(/\bp50\b|\bp95\b|\bp99\b/i)).not.toBeInTheDocument();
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
  it("has no axe violations in form, running, detail and compare states", async () => {
    const user = userEvent.setup();
    let finish: (r: BenchmarkRecord) => void = () => undefined;
    const { api, records } = benchApi([rec("a"), rec("b")], { runBenchmark: vi.fn(() => new Promise<BenchmarkRecord>((resolve) => (finish = resolve))) });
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
    await fill(user);
    await user.click(runButton());
    await screen.findByText(/Running benchmark…/);
    expect(await axe(container)).toHaveNoViolations();
    records.push(rec("z"));
    await act(async () => finish(rec("z")));
  });
  it("is keyboard operable: the Run button is reachable by Tab", async () => {
    const user = userEvent.setup();
    renderApp(benchApi([]).api, "/benchmarks");
    await screen.findByRole("textbox", { name: "Prompt" });
    for (let i = 0; i < 30 && document.activeElement !== runButton(); i += 1) await user.tab();
    expect(runButton()).toHaveFocus();
  });
});
