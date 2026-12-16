import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { FailureEvent, FailureEventPage, HistogramSeries, MetricSeries, ObservabilitySummary, Quantile } from "../../domain/observability";
import { makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const q = (value: number | null, n: number, requiredN: number): Quantile => ({ value, n, requiredN, reason: value === null ? "insufficient_samples" : null });
const counter = (name: string, labels: Record<string, string>, value: number): MetricSeries => ({ name, labels, value });
const http = (cls: string, value: number, route = "/health") => counter("http_requests_total", { route, method: "GET", status_class: cls }, value);
const hist = (name: string, labels: Record<string, string>, count: number, p50: number | null): HistogramSeries => ({
  name,
  labels,
  count,
  sum: count * 10,
  buckets: [],
  p50: q(p50, count, 5),
  p95: q(null, count, 20),
  p99: q(null, count, 100),
  method: "histogram_bucket_upper_bound",
});
const summary = (over: Partial<ObservabilitySummary> = {}): ObservabilitySummary => ({ startedAt: new Date("2026-12-16T08:00:00Z"), uptimeS: 60, counters: [], gauges: [], histograms: [], internalErrors: 0, source: "live", ...over });
const failure = (over: Partial<FailureEvent> = {}): FailureEvent => ({ time: new Date("2026-12-16T08:05:00Z"), requestId: "rid-77", route: "/v1/runs/{request_id}", method: "GET", status: 404, errorCode: "run_not_found", durationMs: 1.5, ...over });
const events = (items: FailureEvent[] = [], dropped = 0): FailureEventPage => ({ items, dropped, capacity: 200, source: "live" });

const apiWith = (s: ObservabilitySummary, e: FailureEventPage = events()) => makeApi({ getObservabilitySummary: vi.fn(() => Promise.resolve(s)), listFailureEvents: vi.fn(() => Promise.resolve(e)) });
const open = async (api = makeApi()) => {
  const view = renderApp(api, "/observability");
  await screen.findByRole("heading", { level: 1, name: "Observability" });
  return view;
};
const region = (name: string) => screen.findByRole("region", { name });

afterEach(() => vi.useRealTimers());

describe("ObservabilityPage", () => {
  it("shows the zero state without a number for missing quantiles", async () => {
    await open();
    expect(await screen.findByText("No requests recorded yet")).toBeInTheDocument();
    expect(screen.getByText(/never prompt or generated text/)).toBeInTheDocument();
    expect(screen.getByText(/reset on restart/)).toBeInTheDocument();
    expect(await screen.findByText("No failures recorded yet.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/NaN|Infinity|undefined/);
  });

  it("shows counts, error rate and the status table", async () => {
    await open(apiWith(summary({ counters: [http("2xx", 6), http("4xx", 3), http("5xx", 1), http("aborted", 2)] })));
    const requests = await region("Requests");
    expect(within(requests).getByText(/Total requests/).parentElement).toHaveTextContent("Total requests: 10");
    expect(within(requests).getByText(/Error rate/).parentElement).toHaveTextContent("40.0 % (4 of 10)");
    const table = within(requests).getByRole("table", { name: "Requests by status class" });
    const rows = within(table).getAllByRole("row").slice(1).map((r) => Array.from(r.querySelectorAll("td,th")).map((c) => c.textContent));
    expect(rows).toEqual([["2xx", "6"], ["3xx", "0"], ["4xx", "3"], ["5xx", "1"], ["aborted", "2"]]);
  });

  it("lists failed inferences by error code, most frequent first", async () => {
    const f = (code: string, v: number) => counter("inference_total", { kind: "generate", outcome: "failed", error_code: code }, v);
    await open(apiWith(summary({ counters: [f("a_code", 1), f("z_code", 4)] })));
    const section = await region("Errors by code");
    const rows = within(section).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["z_code4", "a_code1"]);
  });

  it("shows the latency table with counts and never a number for insufficient samples", async () => {
    await open(apiWith(summary({ histograms: [hist("ttft_ms", { kind: "generate" }, 6, 50), hist("total_ms", { kind: "stream" }, 3, null)] })));
    const section = await region("Latency and waiting");
    const table = within(section).getByRole("table", { name: "Latency and waiting" });
    const ttft = within(table).getByRole("row", { name: /Time to first token \(generate\)/ });
    expect(ttft).toHaveTextContent("6");
    expect(ttft).toHaveTextContent("≤ 50 ms");
    expect(ttft).toHaveTextContent("n/a (insufficient samples: 6 of 20 needed)");
    const total = within(table).getByRole("row", { name: /Total time \(stream\)/ });
    expect(total).toHaveTextContent("n/a (insufficient samples: 3 of 5 needed)");
    expect(total.textContent).not.toMatch(/≤/);
    expect(within(section).getByText(/upper bound of the histogram bucket/i)).toBeInTheDocument();
  });

  it("renders recent failures as text even with HTML in the route or code", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    const { container } = await open(apiWith(summary(), events([failure({ route: evil, errorCode: evil })], 3)));
    const section = await region("Recent failures");
    expect(await within(section).findByText("rid-77")).toBeInTheDocument();
    expect(within(section).getByText("rid-77").tagName).toBe("CODE");
    expect(container.querySelector("img")).toBeNull();
    expect(section.textContent).toContain(evil);
    expect(section).toHaveTextContent("3 older failures were dropped");
    expect(within(section).getByText("404")).toBeInTheDocument();
  });

  it("refetches both when Refresh is pressed", async () => {
    const api = makeApi();
    await open(api);
    await waitFor(() => expect(api.getObservabilitySummary).toHaveBeenCalledTimes(1));
    await userEvent.setup().click(screen.getByRole("button", { name: "Refresh metrics" }));
    await waitFor(() => expect(api.getObservabilitySummary).toHaveBeenCalledTimes(2));
    expect(api.listFailureEvents).toHaveBeenCalledTimes(2);
  });

  it("auto-refresh is off by default and polls every 5 s once enabled", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = makeApi();
    await open(api);
    const box = screen.getByRole("checkbox", { name: "Auto-refresh every 5 s" });
    expect(box).not.toBeChecked();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(1);
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(box);
    await act(() => vi.advanceTimersByTimeAsync(5100));
    expect(vi.mocked(api.getObservabilitySummary).mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("labels demo data and cannot auto-refresh", async () => {
    await open(new DemoInferxApi());
    expect(await screen.findByText("Demo data: invented for illustration, not measurements")).toBeInTheDocument();
    const box = screen.getByRole("checkbox", { name: "Auto-refresh every 5 s" });
    expect(box).toBeDisabled();
    expect(screen.getByText(/Auto-refresh is unavailable in demo mode/)).toBeInTheDocument();
  });

  it("shows an alert with the request id when the summary fails", async () => {
    const api = makeApi({ getObservabilitySummary: vi.fn(() => Promise.reject(new ApiError("network_error", "could not reach the backend", 0, "rid-9"))) });
    await open(api);
    expect(await screen.findByRole("alert")).toHaveTextContent("could not reach the backend");
    expect(screen.getByRole("alert")).toHaveTextContent("Request ID: rid-9");
  });

  it("shows queue depth and the model state under Right now", async () => {
    await open(apiWith(summary({ gauges: [counter("queue_waiting", {}, 2), counter("queue_running", {}, 1)] })));
    const now = await region("Right now");
    expect((await within(now).findByText(/Waiting in queue/)).parentElement).toHaveTextContent("Waiting in queue: 2");
    expect(within(now).getByText(/Running/).parentElement).toHaveTextContent("Running: 1");
    expect((await within(now).findByText(/Model state/)).parentElement).toHaveTextContent("Model state: ready");
  });

  it("has no axe violations when loaded, empty or failing", async () => {
    const loaded = await open(apiWith(summary({ counters: [http("2xx", 2), http("5xx", 1)], histograms: [hist("ttft_ms", { kind: "generate" }, 6, 50)] }), events([failure()])));
    await screen.findByText("rid-77");
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).toBeNull());
    expect(await axe(loaded.container)).toHaveNoViolations();
    loaded.unmount();
    const empty = await open();
    await screen.findByText("No requests recorded yet");
    expect(await axe(empty.container)).toHaveNoViolations();
    empty.unmount();
    const failing = await open(makeApi({ getObservabilitySummary: vi.fn(() => Promise.reject(new ApiError("network_error", "could not reach the backend", 0))) }));
    await screen.findByRole("alert");
    expect(await axe(failing.container)).toHaveNoViolations();
  });
});
