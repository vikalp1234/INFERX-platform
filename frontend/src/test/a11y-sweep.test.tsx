import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { describe, expect, it } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../adapters/demo/demo-inferx-api";
import { ApiError } from "../domain/api-error";
import { makeApi } from "./fake-api";
import { renderApp } from "./render-app";

const ROUTES = [
  ["/", "Overview"],
  ["/playground", "Playground"],
  ["/visualizer", "Inference visualizer"],
  ["/benchmarks", "Benchmark Lab"],
  ["/evaluation", "Evaluation"],
  ["/observability", "Observability"],
  ["/experiments", "Experiments"],
  ["/registry", "Model registry"],
] as const;

const failing = () => {
  const reject = () => Promise.reject(new ApiError("network_error", "could not reach the backend", 0));
  return makeApi({
    getModelStatus: vi.fn(reject),
    listRuns: vi.fn(reject),
    listBenchmarks: vi.fn(reject),
    listExperiments: vi.fn(reject),
    listEvaluations: vi.fn(reject),
    getObservabilitySummary: vi.fn(reject),
    listFailureEvents: vi.fn(reject),
    getBenchmark: vi.fn(reject),
  });
};

// First on purpose: modules are not cached yet, so the lazy fallback is visible.
describe("lazy routes", () => {
  it("shows an aria-busy fallback while a page chunk loads", () => {
    renderApp(makeApi(), "/benchmarks");
    expect(screen.getByText("Loading page…").closest('[aria-busy="true"]')).not.toBeNull();
  });
});

describe.each(ROUTES)("route %s", (path, heading) => {
  it("renders exactly one h1 and no axe violations (loaded, empty)", async () => {
    const { container } = renderApp(makeApi(), path);
    await screen.findByRole("heading", { level: 1, name: heading });
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).toBeNull());
    expect(await axe(container)).toHaveNoViolations();
  });
  it("has no axe violations when the backend fails", async () => {
    const { container } = renderApp(failing(), path);
    await screen.findByRole("heading", { level: 1, name: heading });
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).toBeNull());
    expect(await axe(container)).toHaveNoViolations();
  });
  it("shows the demo banner and no axe violations in demo mode", async () => {
    const { container } = renderApp(new DemoInferxApi(), path);
    await screen.findByRole("heading", { level: 1, name: heading });
    expect(screen.getByText(/Demo mode — sample data, not measurements/)).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).toBeNull());
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("navigation", () => {
  it("lists exactly the eight real pages in order and marks the current one", async () => {
    renderApp(makeApi(), "/benchmarks");
    const nav = screen.getByRole("navigation", { name: /main/i });
    expect(Array.from(nav.querySelectorAll("a")).map((a) => a.textContent)).toEqual(["Overview", "Playground", "Visualizer", "Benchmarks", "Evaluation", "Observability", "Experiments", "Model registry"]);
    expect(screen.getByRole("link", { name: "Benchmarks" })).toHaveAttribute("aria-current", "page");
  });
  it("moves focus to main after navigating (useEffect focus on route change)", async () => {
    const user = userEvent.setup();
    renderApp(makeApi(), "/");
    await screen.findByRole("heading", { level: 1, name: "Overview" });
    await user.click(screen.getByRole("link", { name: "Playground" }));
    await screen.findByRole("heading", { level: 1, name: "Playground" });
    expect(screen.getByRole("main")).toHaveFocus();
  });
  it("still shows NotFound for an unknown route", async () => {
    renderApp(makeApi(), "/nope");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/not found/i);
  });
});
