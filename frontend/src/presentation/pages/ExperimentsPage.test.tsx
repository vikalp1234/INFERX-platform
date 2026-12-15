import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { Experiment, ExperimentRun } from "../../domain/experiment";
import { DEMO_EXPERIMENT_RESULTS } from "../../adapters/demo/fixtures";
import type { ExperimentResults } from "../../domain/experiment";
import { READY, makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const evil = "<img src=x onerror=alert(1)>";
const PROMPT = "PROMPT-TEXT-MARKER-QQ hello";

const exp = (over: Partial<Experiment> = {}): Experiment => ({
  experimentId: "exp-1",
  name: "repeat-1",
  question: "Stable?",
  kind: "repeat",
  createdAt: new Date("2026-12-15T10:00:00Z"),
  warmupRuns: 1,
  measuredRuns: 20,
  config: {},
  promptSha256: "ab".repeat(32),
  promptChars: 28,
  sweepTargets: null,
  sweepFillerVersion: null,
  source: "live",
  ...over,
});
const run = (over: Partial<ExperimentRun> = {}): ExperimentRun => ({
  runId: "run-1",
  experimentId: "exp-1",
  createdAt: new Date(),
  finishedAt: null,
  status: "running",
  errorCode: null,
  pointsPlanned: 3,
  pointsDone: 1,
  ...over,
});

function expApi(items: Experiment[] = [exp()], extra: Parameters<typeof makeApi>[0] = {}) {
  const state: { run: ExperimentRun | null; items: Experiment[] } = { run: null, items: [...items] };
  const api = makeApi({
    listExperiments: vi.fn(() => Promise.resolve({ items: state.items, total: state.items.length })),
    createExperiment: vi.fn((req) => {
      const created = exp({ experimentId: "exp-new", name: req.name, kind: req.kind, sweepTargets: req.sweepTargets, promptSha256: req.prompt ? "cd".repeat(32) : null, promptChars: req.prompt?.length ?? null });
      state.items = [created, ...state.items];
      return Promise.resolve(created);
    }),
    startExperimentRun: vi.fn(() => {
      state.run = run();
      return Promise.resolve(state.run);
    }),
    getExperimentRun: vi.fn(() => (state.run ? Promise.resolve(state.run) : Promise.reject(new ApiError("experiment_run_not_found", "gone", 404)))),
    cancelExperimentRun: vi.fn(() => {
      state.run = run({ status: "cancelled", pointsDone: 2 });
      return Promise.resolve(state.run);
    }),
    ...extra,
  });
  return { api, state };
}

afterEach(() => vi.restoreAllMocks());

const runButton = () => screen.getByRole("button", { name: "Run experiment" });
const pick = async (user: ReturnType<typeof userEvent.setup>, name: string) => user.click(await screen.findByRole("button", { name: `Select ${name}` }));

describe("create", () => {
  it("shows validation messages and does not call the API", async () => {
    const user = userEvent.setup();
    const { api } = expApi([]);
    renderApp(api, "/experiments");
    await user.click(await screen.findByRole("button", { name: "Create experiment" }));
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(/Name must start/);
    expect(alert).toHaveTextContent(/Question must be/);
    expect(alert).toHaveTextContent(/needs a prompt/);
    expect(api.createExperiment).not.toHaveBeenCalled();
  });

  it("creates a repeat experiment, clears the prompt field and selects the new row", async () => {
    const user = userEvent.setup();
    const { api } = expApi([]);
    renderApp(api, "/experiments");
    await user.type(await screen.findByLabelText("Name"), "my-repeat");
    await user.type(screen.getByLabelText("Question"), "Is it stable?");
    await user.type(screen.getByLabelText("Prompt"), PROMPT);
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    expect(api.createExperiment).toHaveBeenCalledWith({ name: "my-repeat", question: "Is it stable?", kind: "repeat", prompt: PROMPT, sweepTargets: null, warmupRuns: 1, measuredRuns: 20, maxNewTokens: null });
    expect(screen.getByLabelText("Prompt")).toHaveValue("");
    expect(await screen.findByRole("heading", { name: /Run “my-repeat”/ })).toBeInTheDocument();
  });

  it("clears the prompt field even when creation is rejected", async () => {
    const user = userEvent.setup();
    const { api } = expApi([], { createExperiment: vi.fn(() => Promise.reject(new ApiError("invalid_request", "bad", 422, "rid-5"))) });
    renderApp(api, "/experiments");
    await user.type(await screen.findByLabelText("Name"), "my-repeat");
    await user.type(screen.getByLabelText("Question"), "Q");
    await user.type(screen.getByLabelText("Prompt"), PROMPT);
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    expect(await screen.findByText("Request ID: rid-5")).toBeInTheDocument();
    expect(screen.getByLabelText("Prompt")).toHaveValue("");
  });

  it("creates a sweep without a prompt using the chosen targets", async () => {
    const user = userEvent.setup();
    const { api } = expApi([]);
    renderApp(api, "/experiments");
    await user.click(await screen.findByRole("radio", { name: "Context-length sweep" }));
    expect(screen.queryByLabelText("Prompt")).toBeNull();
    await user.type(screen.getByLabelText("Name"), "my-sweep");
    await user.type(screen.getByLabelText("Question"), "Context?");
    await user.click(screen.getByRole("checkbox", { name: "128 tokens" }));
    await user.click(screen.getByRole("checkbox", { name: "32 tokens" }));
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    expect(vi.mocked(api.createExperiment).mock.calls[0]?.[0]).toMatchObject({ kind: "context_sweep", prompt: null, sweepTargets: [16, 32, 64, 256] });
  });
});

describe("list", () => {
  it("shows an empty state, an error state and inert hostile text", async () => {
    const empty = renderApp(expApi([]).api, "/experiments");
    expect(await screen.findByText(/No experiments yet/)).toBeInTheDocument();
    empty.unmount();
    const failing = renderApp(expApi([], { listExperiments: vi.fn(() => Promise.reject(new ApiError("network_error", "could not reach", 0))) }).api, "/experiments");
    expect(await screen.findByText("could not reach")).toBeInTheDocument();
    failing.unmount();
    const { container } = renderApp(expApi([exp({ name: evil })]).api, "/experiments");
    expect(await screen.findByText(evil)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("run", () => {
  it("requires the prompt text, shows the stored hash and clears the field after starting", async () => {
    const user = userEvent.setup();
    const { api } = expApi();
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    expect(screen.getByText("ab".repeat(32))).toBeInTheDocument();
    expect(screen.getByText(/28 characters/)).toBeInTheDocument();
    await user.click(runButton());
    expect(api.startExperimentRun).not.toHaveBeenCalled();
    expect(screen.getByText("Enter the prompt text to repeat.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Prompt text to repeat"), PROMPT);
    await user.click(runButton());
    expect(api.startExperimentRun).toHaveBeenCalledWith("exp-1", PROMPT);
    expect(screen.getByLabelText("Prompt text to repeat")).toHaveValue("");
  });

  it("shows progress and Cancel while running; a double click cancels once; then reports cancelled", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, promptChars: null, sweepTargets: [16, 64, 128] })]);
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(runButton());
    expect(await screen.findByText(/Running experiment… 1\/3 points/)).toBeInTheDocument();
    expect(screen.getByText(/Cancel takes effect after the current generation finishes/)).toBeInTheDocument();
    expect(runButton()).toBeDisabled();
    const cancel = screen.getByRole("button", { name: "Cancel run" });
    await user.dblClick(cancel);
    await waitFor(() => expect(api.cancelExperimentRun).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Run cancelled after 2 of 3 points; partial results are kept/)).toBeInTheDocument();
  });

  it("re-adopts a running run on mount without starting a new one", async () => {
    const { api } = expApi([exp()], { listActiveExperimentRuns: vi.fn(() => Promise.resolve([run({ pointsDone: 2 })])), getExperimentRun: vi.fn(() => Promise.resolve(run({ pointsDone: 2 }))) });
    renderApp(api, "/experiments");
    expect(await screen.findByText(/Running experiment… 2\/3 points/)).toBeInTheDocument();
    expect(api.startExperimentRun).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Cancel run" })).toBeEnabled();
  });

  it("says the run is gone on a 404 poll and lets the user start again", async () => {
    const user = userEvent.setup();
    const { api, state } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })]);
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(runButton());
    await screen.findByText(/Running experiment…/);
    state.run = null;
    expect(await screen.findByText(/no longer available/i, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(runButton()).toBeEnabled();
    await user.click(runButton());
    await waitFor(() => expect(api.startExperimentRun).toHaveBeenCalledTimes(2));
  });

  it.each([
    ["failed", "inference_failed", /Run failed \(inference_failed\)/],
    ["failed", "interrupted", /The server restarted during this run/],
    ["completed", null, /Run completed \(3 of 3 points\)/],
  ] as const)("renders the terminal %s state (%s)", async (status, errorCode, text) => {
    const user = userEvent.setup();
    const done = run({ status, errorCode, pointsDone: status === "completed" ? 3 : 1 });
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })], { startExperimentRun: vi.fn(() => Promise.resolve(done)), getExperimentRun: vi.fn(() => Promise.resolve(done)) });
    const { container } = renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(runButton());
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it("shows the fixed message for a wrong prompt and nothing about the input", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp()], { startExperimentRun: vi.fn(() => Promise.reject(new ApiError("prompt_hash_mismatch", `server says ${PROMPT}`, 422, "rid-7"))) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.type(screen.getByLabelText("Prompt text to repeat"), PROMPT);
    await user.click(runButton());
    expect(await screen.findByText("That text is not the prompt this experiment was created with.")).toBeInTheDocument();
    expect(screen.getByText("Request ID: rid-7")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(PROMPT);
    expect(screen.getByLabelText("Prompt text to repeat")).toHaveValue("");
  });

  it("shows the 429 alert with its request ID", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })], { startExperimentRun: vi.fn(() => Promise.reject(new ApiError("overloaded", "A run or benchmark is already in progress.", 429, "rid-9"))) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(runButton());
    expect(await screen.findByText("A run or benchmark is already in progress.")).toBeInTheDocument();
    expect(screen.getByText("Request ID: rid-9")).toBeInTheDocument();
    expect(runButton()).toBeEnabled();
  });

  it("disables Run with a reason when the model is not loaded", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp()], { getModelStatus: vi.fn(() => Promise.resolve({ ...READY, loaded: false, state: "unloaded" as const })) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    expect(await screen.findByText(/Load the model first/)).toBeInTheDocument();
    expect(runButton()).toBeDisabled();
  });

  it("is operable by keyboard: template radios, target checkboxes, Run and Cancel", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })]);
    renderApp(api, "/experiments");
    const radio = await screen.findByRole("radio", { name: "Repeat a prompt" });
    radio.focus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("radio", { name: "Context-length sweep" })).toBeChecked();
    const box = screen.getByRole("checkbox", { name: "512 tokens" });
    box.focus();
    await user.keyboard(" ");
    expect(box).toBeChecked();
    await pick(user, "repeat-1");
    runButton().focus();
    await user.keyboard("{Enter}");
    const cancel = await screen.findByRole("button", { name: "Cancel run" });
    cancel.focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(api.cancelExperimentRun).toHaveBeenCalledTimes(1));
  });
});

describe("demo mode", () => {
  it("shows demo experiments, disables create and run with the explanation and never fetches", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(globalThis, "fetch");
    const { container } = renderApp(new DemoInferxApi(), "/experiments");
    expect(await screen.findByText("demo-context-sweep")).toBeInTheDocument();
    expect(screen.getAllByText("demo").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Create experiment" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Select demo-context-sweep" }));
    expect(runButton()).toBeDisabled();
    expect(screen.getAllByText(/cannot be created or run in demo mode/).length).toBeGreaterThan(0);
    expect(await axe(container)).toHaveNoViolations();
    expect(spy).not.toHaveBeenCalled();
    await act(async () => undefined);
  });
});

describe("accessibility", () => {
  it("has no axe violations idle and while running", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })]);
    const { container } = renderApp(api, "/experiments");
    await screen.findByRole("button", { name: "Select repeat-1" });
    expect(await axe(container)).toHaveNoViolations();
    await pick(user, "repeat-1");
    await user.click(runButton());
    await screen.findByRole("button", { name: "Cancel run" });
    expect(await axe(container)).toHaveNoViolations();
  });
});

const liveResults = (kind: "context_sweep" | "repeat" = "context_sweep"): ExperimentResults => {
  const r = DEMO_EXPERIMENT_RESULTS.find((x) => x.experiment.kind === kind)!;
  return { ...r, experiment: { ...r.experiment, experimentId: "exp-1", source: "live" }, points: r.points.map((p) => ({ ...p, benchmark: { ...p.benchmark, source: "live" as const } })) };
};

describe("results", () => {
  it("shows results for the selected experiment, with warnings first", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp()], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    expect(await screen.findByRole("region", { name: "Warnings and run status" })).toBeInTheDocument();
    expect(api.getExperimentResults).toHaveBeenCalledWith("exp-1", undefined);
    expect(screen.getByRole("table", { name: "Points" })).toBeInTheDocument();
  });

  it("says there are no runs yet instead of an error", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp()], { getExperimentResults: vi.fn(() => Promise.reject(new ApiError("experiment_run_not_found", "no runs", 404))) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    expect(await screen.findByText(/no runs yet/i)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("refetches results when a run finishes", async () => {
    const user = userEvent.setup();
    const { api, state } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await screen.findByRole("table", { name: "Points" });
    const before = vi.mocked(api.getExperimentResults).mock.calls.length;
    await user.click(runButton());
    await screen.findByText(/Running experiment…/);
    state.run = run({ status: "completed", pointsDone: 3 });
    await waitFor(() => expect(vi.mocked(api.getExperimentResults).mock.calls.length).toBeGreaterThan(before), { timeout: 4000 });
  });

  it("downloads the report for the shown run", async () => {
    const user = userEvent.setup();
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const { api } = expApi([exp()], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(await screen.findByRole("button", { name: "Download HTML report" }));
    expect(api.exportExperimentReport).toHaveBeenCalledWith("exp-1", "html", "demo-run-sweep");
  });

  it("deletes through a confirmation, clears the selection, and Cancel keeps it", async () => {
    const user = userEvent.setup();
    const { api, state } = expApi([exp()], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())), deleteExperiment: vi.fn(() => Promise.resolve()) });
    vi.mocked(api.deleteExperiment).mockImplementation(() => {
      state.items = [];
      return Promise.resolve();
    });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(await screen.findByRole("button", { name: "Delete experiment" }));
    expect(screen.getByRole("dialog")).toHaveTextContent(/5 benchmark record\(s\)/);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.deleteExperiment).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Delete experiment" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.deleteExperiment).toHaveBeenCalledWith("exp-1"));
    await waitFor(() => expect(screen.queryByRole("table", { name: "Points" })).toBeNull());
    expect(await screen.findByText(/No experiments yet/)).toBeInTheDocument();
  });

  it("shows a 409 from delete with its request ID and keeps the results", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp()], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())), deleteExperiment: vi.fn(() => Promise.reject(new ApiError("experiment_running", "A run is active.", 409, "rid-3"))) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await user.click(await screen.findByRole("button", { name: "Delete experiment" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Request ID: rid-3")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Points" })).toBeInTheDocument();
  });

  it("disables delete while a run is active", async () => {
    const user = userEvent.setup();
    const { api } = expApi([exp({ kind: "context_sweep", promptSha256: null, sweepTargets: [16] })], { getExperimentResults: vi.fn(() => Promise.resolve(liveResults())) });
    renderApp(api, "/experiments");
    await pick(user, "repeat-1");
    await screen.findByRole("table", { name: "Points" });
    await user.click(runButton());
    await screen.findByText(/Running experiment…/);
    expect(screen.getByRole("button", { name: "Delete experiment" })).toBeDisabled();
    expect(screen.getByText("Deleting is disabled while a run is active.")).toBeInTheDocument();
  });

  it("shows demo results badged demo with report and delete disabled", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(globalThis, "fetch");
    const { container } = renderApp(new DemoInferxApi(), "/experiments");
    await user.click(await screen.findByRole("button", { name: "Select demo-context-sweep" }));
    expect(await screen.findByRole("table", { name: "Points" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Markdown report" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Delete experiment" })).toBeDisabled();
    expect(screen.queryByText("measured")).toBeNull();
    expect(await axe(container)).toHaveNoViolations();
    expect(spy).not.toHaveBeenCalled();
  });
});
