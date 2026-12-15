import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "../../domain/api-error";
import type { Experiment } from "../../domain/experiment";
import type { ModelStatus } from "../../domain/model";
import { REDUCED_ENGINE, engineWith, makeApi, statusWith } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";
import { doneEvent, makeStream, tokenEvent } from "../../test/stream-helpers";

const REASON = "Not supported by the reduced engine.";
const apiWith = (engine: Parameters<typeof statusWith>[0], extra: Parameters<typeof makeApi>[0] = {}) => makeApi({ getModelStatus: vi.fn(() => Promise.resolve(statusWith(engine))), ...extra });

describe("Playground with a reduced engine", () => {
  it("disables the unsupported sampling controls with the reason and leaves top-p enabled", async () => {
    renderApp(apiWith(REDUCED_ENGINE), "/playground");
    await waitFor(() => expect(screen.getByLabelText("Top-k")).toBeDisabled());
    for (const name of ["Top-k", "Repetition penalty", "Seed"]) expect(screen.getByLabelText(name)).toBeDisabled();
    expect(screen.getByLabelText("Top-p")).toBeEnabled();
    expect(screen.getByLabelText("Temperature")).toBeEnabled();
    expect(screen.getAllByText(REASON)).toHaveLength(3);
  });

  it("does not send a value typed before the engine was known, for a disabled control", async () => {
    const s = makeStream();
    let resolveStatus: (value: ModelStatus) => void = () => undefined;
    const api = makeApi({ streamGenerate: vi.fn(s.gen), getModelStatus: vi.fn(() => new Promise<ModelStatus>((resolve) => (resolveStatus = resolve))) });
    const user = userEvent.setup();
    renderApp(api, "/playground");
    await user.type(await screen.findByLabelText("Seed"), "5");
    act(() => resolveStatus(statusWith(REDUCED_ENGINE)));
    await waitFor(() => expect(screen.getByLabelText("Seed")).toBeDisabled());
    expect(screen.getByLabelText("Seed")).toHaveValue("");
    await user.type(screen.getByRole("textbox", { name: /prompt/i }), "hi");
    await user.click(screen.getByRole("button", { name: "Generate" }));
    await waitFor(() => expect(s.state.started).toBe(1));
    expect(api.streamGenerate).toHaveBeenCalledWith(expect.objectContaining({ seed: null }), expect.anything());
  });

  it("shows Stop disabled with its reason when the engine cannot cancel", async () => {
    const s = makeStream();
    const user = userEvent.setup();
    renderApp(apiWith(REDUCED_ENGINE, { streamGenerate: s.gen }), "/playground");
    await user.type(await screen.findByRole("textbox", { name: /prompt/i }), "hi");
    await user.click(screen.getByRole("button", { name: "Generate" }));
    const stop = await screen.findByRole("button", { name: "Stop" });
    expect(stop).toBeDisabled();
    expect(screen.getByText(`Stop: ${REASON}`)).toBeInTheDocument();
    act(() => s.push(tokenEvent(0, "a"), doneEvent()));
  });

  it("disables Generate with the reason when the engine cannot stream", async () => {
    renderApp(apiWith(engineWith({ streaming: false })), "/playground");
    await waitFor(() => expect(screen.getByRole("button", { name: "Generate" })).toBeDisabled());
    expect(screen.getAllByText(REASON).length).toBeGreaterThanOrEqual(1);
  });

  it("leaves every control enabled and claims nothing when the server reports no engine", async () => {
    renderApp(apiWith(null), "/playground");
    await screen.findByRole("textbox", { name: /prompt/i });
    for (const name of ["Top-k", "Top-p", "Repetition penalty", "Seed"]) expect(screen.getByLabelText(name)).toBeEnabled();
    expect(screen.queryByText(/Not supported by/)).not.toBeInTheDocument();
  });

  it("shows a server 422 unsupported_capability as an alert with the request id", async () => {
    const api = apiWith(null, {
      // eslint-disable-next-line require-yield
      streamGenerate: vi.fn(async function* () {
        throw new ApiError("unsupported_capability", "this engine does not support: top_k", 422, "rid-9");
      }),
    });
    renderApp(api, "/playground");
    const user = userEvent.setup();
    await user.type(await screen.findByRole("textbox", { name: /prompt/i }), "hello");
    await user.click(screen.getByRole("button", { name: "Generate" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("this engine does not support: top_k");
    expect(alert).toHaveTextContent("Request ID: rid-9");
  });

  it("has no axe violations in the reduced state", async () => {
    const { container } = renderApp(apiWith(REDUCED_ENGINE), "/playground");
    await waitFor(() => expect(screen.getByLabelText("Top-k")).toBeDisabled());
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("Benchmark Lab and Experiments with a reduced engine", () => {
  it("disables the unsupported benchmark controls with the reason", async () => {
    renderApp(apiWith(REDUCED_ENGINE), "/benchmarks");
    await waitFor(() => expect(screen.getByLabelText("Seed")).toBeDisabled());
    expect(screen.getByLabelText("Top-k")).toBeDisabled();
    expect(screen.getByLabelText("Repetition penalty")).toBeDisabled();
    expect(screen.getByLabelText("Top-p")).toBeEnabled();
  });

  it("disables Run benchmark with the reason when the engine has no token timings", async () => {
    renderApp(apiWith(engineWith({ token_timings: false })), "/benchmarks");
    await waitFor(() => expect(screen.getByRole("button", { name: "Run benchmark" })).toBeDisabled());
    expect(screen.getAllByText(REASON)).toHaveLength(4);
  });

  const experiment = (over: Partial<Experiment>): Experiment => ({
    experimentId: "exp-1", name: "sweep-1", question: "Q?", kind: "context_sweep", createdAt: new Date("2026-12-15T10:00:00Z"),
    warmupRuns: 1, measuredRuns: 20, config: {}, promptSha256: null, promptChars: null, sweepTargets: [16, 64], sweepFillerVersion: "v1", source: "live", ...over,
  });  // prettier-ignore

  it("disables Run experiment with the reason when the engine has no token timings", async () => {
    const api = apiWith(engineWith({ token_timings: false }), { listExperiments: vi.fn(() => Promise.resolve({ items: [experiment({})], total: 1 })) });
    renderApp(api, "/experiments");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Select sweep-1" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Run experiment" })).toBeDisabled());
    expect(screen.getAllByText(REASON).length).toBeGreaterThanOrEqual(1);
  });

  it("disables Run experiment for a sweep when the engine cannot estimate the KV cache", async () => {
    const api = apiWith(engineWith({ kv_cache_estimate: false }), { listExperiments: vi.fn(() => Promise.resolve({ items: [experiment({})], total: 1 })) });
    renderApp(api, "/experiments");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Select sweep-1" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Run experiment" })).toBeDisabled());
  });

  it("leaves a repeat experiment runnable when only the KV estimate is missing", async () => {
    const api = apiWith(engineWith({ kv_cache_estimate: false }), { listExperiments: vi.fn(() => Promise.resolve({ items: [experiment({ kind: "repeat", sweepTargets: null, promptSha256: "ab".repeat(32), promptChars: 5 })], total: 1 })) });
    renderApp(api, "/experiments");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Select sweep-1" }));
    await screen.findByRole("button", { name: "Run experiment" });
    expect(screen.queryByText(REASON)).not.toBeInTheDocument();
  });
});

describe("Model registry engine section", () => {
  it("lists the engine and every capability as words, not colour alone", async () => {
    renderApp(apiWith(REDUCED_ENGINE), "/registry");
    const section = await screen.findByRole("region", { name: "Engine" });
    expect(within(section).getByText("reduced")).toBeInTheDocument();
    const rows = within(section).getAllByRole("row");
    expect(rows).toHaveLength(11);
    const row = (name: string) => rows.find((r) => within(r).queryByText(name))!;
    expect(row("top_p")).toHaveTextContent("Supported");
    expect(row("seed")).toHaveTextContent("Not supported");
    expect(row("batching")).toHaveTextContent("Not supported");
    expect(await axe(section)).toHaveNoViolations();
  });

  it("says the engine is not reported by an older server", async () => {
    renderApp(apiWith(null), "/registry");
    expect(await screen.findByText("Engine not reported by this server.")).toBeInTheDocument();
  });
});
