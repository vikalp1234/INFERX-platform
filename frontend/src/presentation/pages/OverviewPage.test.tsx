import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { axe } from "vitest-axe";
import { describe, expect, it, vi } from "vitest";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { DEMO_RUNS } from "../../adapters/demo/fixtures";
import { HttpInferxApi } from "../../adapters/http/http-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { SystemResources } from "../../domain/resources";
import { BASE, modelBody, okHandlers, runBody } from "../../test/msw-handlers";
import { READY, makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";
import { server } from "../../test/server";

const rows = () => within(screen.getByRole("table", { name: /recent runs/i })).getAllByRole("row").slice(1);

describe("Overview with the demo adapter", () => {
  it("shows demo badges on every metric and the table matches the fixtures", async () => {
    renderApp(new DemoInferxApi());
    expect(await screen.findByRole("table", { name: /recent runs/i })).toBeInTheDocument();
    expect(rows()).toHaveLength(10);
    const table = screen.getByRole("table", { name: /recent runs/i });
    expect(within(table).getAllByText("demo").length).toBe(40); // 10 rows x 4 metrics
    expect(within(table).queryByText("measured")).not.toBeInTheDocument();
    const newest = [...DEMO_RUNS].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime())[0]!;
    expect(rows()[0]).toHaveTextContent(newest.status);
  });

  it("labels failed and cancelled rows and renders null metrics as n/a, never 0 or NaN", async () => {
    renderApp(new DemoInferxApi());
    await screen.findByRole("table", { name: /recent runs/i });
    const text = screen.getByRole("table", { name: /recent runs/i }).textContent ?? "";
    expect(text).toMatch(/failed/);
    expect(text).toMatch(/cancelled/);
    expect(text).toMatch(/n\/a \(needs ≥ 2 output tokens\)/);
    expect(text).not.toMatch(/NaN|undefined/);
  });

  it("shows the status card, definitions next to the chart, and has no a11y violations", async () => {
    const { container } = renderApp(new DemoInferxApi());
    await screen.findByRole("table", { name: /recent runs/i });
    expect(screen.getByText("demo/sample-model")).toBeInTheDocument();
    expect(screen.getByText(/The table above is the text alternative/i)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: /metric definitions/i })).getByText("Decode TPS")).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("Overview with the live adapter", () => {
  it("shows measured badges and no demo banner", async () => {
    server.use(...okHandlers);
    renderApp(new HttpInferxApi(BASE));
    const table = await screen.findByRole("table", { name: /recent runs/i });
    expect(within(table).getAllByText("measured")).toHaveLength(4);
    expect(screen.queryByText(/Demo mode/)).not.toBeInTheDocument();
    expect(screen.getByText(modelBody.model_id)).toBeInTheDocument();
  });

  it("renders a hostile model id as text and creates no img element", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    server.use(http.get(`${BASE}/v1/model`, () => HttpResponse.json({ ...modelBody, model_id: evil })), ...okHandlers);
    const { container } = renderApp(new HttpInferxApi(BASE));
    expect(await screen.findByText(evil)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders one-token runs without zeros", async () => {
    server.use(
      http.get(`${BASE}/v1/runs`, () =>
        HttpResponse.json({ items: [{ ...runBody, output_tokens: 1, tpot_ms: null, decode_tps: null }], total: 1, limit: 10, offset: 0 }),
      ),
      ...okHandlers,
    );
    renderApp(new HttpInferxApi(BASE));
    const table = await screen.findByRole("table", { name: /recent runs/i });
    expect(within(table).getAllByText("n/a (needs ≥ 2 output tokens)")).toHaveLength(2);
  });
});

describe("Overview states", () => {
  it("shows an empty state when there are no runs", async () => {
    renderApp(makeApi());
    expect(await screen.findByText(/No runs yet — run a generation against the API/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows a runs error but still renders the status card", async () => {
    const api = makeApi({ listRuns: vi.fn(() => Promise.reject(new ApiError("persistence_unavailable", "run store unavailable", 503, "rid-7"))) });
    renderApp(api);
    expect(await screen.findByText(/Could not load runs/)).toBeInTheDocument();
    expect(await screen.findByText(READY.modelId)).toBeInTheDocument();
  });

  it("marks loading sections busy", () => {
    const pending = new Promise<never>(() => undefined);
    renderApp(makeApi({ getModelStatus: () => pending, listRuns: () => pending }));
    expect(document.querySelectorAll('[aria-busy="true"]').length).toBeGreaterThanOrEqual(2);
  });

  it("explains the chart in text, with count and ranges", async () => {
    renderApp(new DemoInferxApi());
    await screen.findByRole("table", { name: /recent runs/i });
    expect(screen.getByText(/10 runs/)).toBeInTheDocument();
  });
});

const snapshot = (over: Partial<SystemResources> = {}): SystemResources => ({
  takenAt: new Date("2026-12-14T09:30:00Z"),
  processCpuPercent: 12.3,
  processRssMb: 300,
  processThreads: 4,
  cpuCount: 8,
  systemCpuPercent: 5,
  ramTotalMb: 16000,
  ramAvailableMb: 800,
  gpu: "not captured",
  note: "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window.",
  source: "live",
  ...over,
});

describe("System resources card", () => {
  const card = () => screen.findByRole("region", { name: "System resources" });

  it("shows measured values, the note and GPU not captured, and never polls", async () => {
    const getSystemResources = vi.fn(() => Promise.resolve(snapshot()));
    renderApp(makeApi({ getSystemResources }), "/");
    const c = await card();
    await within(c).findByText(/12\.3 % of one core/);
    expect(c).toHaveTextContent("300.0 MB");
    expect(c).toHaveTextContent("800.0 MB");
    expect(c).toHaveTextContent("16,000.0 MB");
    expect(c).toHaveTextContent("4 threads");
    expect(c).toHaveTextContent("GPU: not captured");
    expect(c).toHaveTextContent("Point-in-time snapshot");
    expect(within(c).getAllByText("measured").length).toBeGreaterThanOrEqual(3);
    expect(c.textContent).not.toMatch(/faster|slower|significant/i);
    await new Promise((r) => setTimeout(r, 2300)); // longer than the model-status poll interval
    expect(getSystemResources).toHaveBeenCalledTimes(1);
  });
  it("refreshes on click and is keyboard operable", async () => {
    const user = userEvent.setup();
    const getSystemResources = vi.fn().mockResolvedValueOnce(snapshot()).mockResolvedValueOnce(snapshot({ processCpuPercent: 77.7 }));
    renderApp(makeApi({ getSystemResources }), "/");
    const c = await card();
    await within(c).findByText(/12\.3 % of one core/);
    await user.tab();
    const refresh = within(c).getByRole("button", { name: "Refresh" });
    refresh.focus();
    expect(refresh).toHaveFocus();
    await user.keyboard("{Enter}");
    await within(c).findByText(/77\.7 % of one core/);
    expect(getSystemResources).toHaveBeenCalledTimes(2);
  });
  it("shows an alert with the request id on failure and recovers on Refresh", async () => {
    const user = userEvent.setup();
    const getSystemResources = vi
      .fn()
      .mockRejectedValueOnce(new ApiError("resources_unavailable", "resource readings unavailable", 503, "rid-77"))
      .mockResolvedValueOnce(snapshot());
    const { container } = renderApp(makeApi({ getSystemResources }), "/");
    const c = await card();
    const alert = await within(c).findByRole("alert");
    expect(alert).toHaveTextContent("resource readings unavailable");
    expect(alert).toHaveTextContent("Request ID: rid-77");
    expect(await axe(container)).toHaveNoViolations();
    await user.click(within(c).getByRole("button", { name: "Refresh" }));
    await within(c).findByText(/12\.3 % of one core/);
    expect(await axe(container)).toHaveNoViolations();
  });
  it("shows demo badges and the demo banner in demo mode", async () => {
    renderApp(new DemoInferxApi(), "/");
    const c = await card();
    await within(c).findByText(/% of one core/);
    expect(within(c).getAllByText("demo").length).toBeGreaterThanOrEqual(3);
    expect(within(c).queryByText("measured")).not.toBeInTheDocument();
    expect(screen.getByText(/Demo mode — sample data, not measurements/)).toBeInTheDocument();
  });
});
