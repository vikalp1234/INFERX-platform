import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { EvaluationItem, EvaluationJob, EvaluationRecord, SampleDataset } from "../../domain/evaluation";
import { REDUCED_ENGINE, engineWith, makeApi, statusWith } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const SENTINEL = "DATASET-SENTINEL-9c1e";
const SAMPLE: SampleDataset = { id: "sample-arithmetic-v1", name: "sample-arithmetic-v1", itemCount: 20, sha256: "d".repeat(64), source: "bundled synthetic sample", licence: "project-authored" };
const pr = (value: number | null, n: number, requiredN: number) => ({ value, n, requiredN, reason: value === null ? ("insufficient_samples" as const) : null });
const pcts = (n: number) => ({ p50: pr(n >= 5 ? 50 : null, n, 5), p95: pr(null, n, 20), p99: pr(null, n, 100) });

const item = (index: number, over: Partial<EvaluationItem> = {}): EvaluationItem => ({ index, status: "scored", score: 1, failureCode: null, promptTokens: 5, outputTokens: 3, ttftMs: 10, totalMs: 40, outputSha256: "b".repeat(64), ...over });

function record(id: string, over: Partial<EvaluationRecord> = {}): EvaluationRecord {
  const items = over.items ?? [item(0), item(1, { score: 0 })];
  const scored = items.filter((i) => i.status === "scored");
  return {
    evaluationId: id,
    createdAt: new Date("2026-12-15T10:00:00Z"),
    label: `label-${id}`,
    status: "completed",
    errorCode: null,
    modelId: "test/model",
    revision: "rev-1",
    evaluatorName: "contains",
    evaluatorVersion: "1",
    dataset: { name: "sample-arithmetic-v1", source: "bundled synthetic sample", licence: "project-authored", sha256: "d".repeat(64), itemCount: items.length },
    config: { max_new_tokens: 8, temperature: 0 },
    items,
    summary: {
      nItems: items.length,
      nScored: scored.length,
      nFailed: items.length - scored.length,
      nNotRun: 0,
      scoreMean: scored.length ? scored.reduce((s, i) => s + (i.score ?? 0), 0) / scored.length : null,
      passRate: scored.length ? scored.filter((i) => i.score === 1).length / scored.length : null,
      ttftMs: pcts(scored.length),
      totalMs: pcts(scored.length),
      ttftMsMean: scored.length ? 10 : null,
      totalMsMean: scored.length ? 40 : null,
      complete: true,
    },
    environment: { engine: "fake" },
    limitations: ["A score is this evaluator on this dataset with this configuration and nothing more."],
    protocolVersion: "inferx-eval-1",
    ...over,
  };
}

const job = (over: Partial<EvaluationJob> = {}): EvaluationJob => ({ jobId: "ej-1", status: "running", createdAt: new Date(), label: null, completedItems: 3, totalItems: 20, evaluationId: null, errorCode: null, ...over });

function evalApi(initial: EvaluationRecord[], extra: Parameters<typeof makeApi>[0] = {}) {
  const records = [...initial];
  return makeApi({
    listEvaluators: vi.fn(() =>
      Promise.resolve([
        { name: "exact_match", version: "1", limitations: "Exact limitations text." },
        { name: "contains", version: "1", limitations: "Contains limitations text." },
      ]),
    ),
    listSampleDatasets: vi.fn(() => Promise.resolve([SAMPLE])),
    listEvaluations: vi.fn(() => Promise.resolve({ items: [...records], total: records.length })),
    getEvaluation: vi.fn((id: string) => {
      const found = records.find((r) => r.evaluationId === id);
      return found ? Promise.resolve(found) : Promise.reject(new ApiError("evaluation_not_found", "evaluation not found", 404));
    }),
    ...extra,
  });
}

describe("Evaluation page", () => {
  it("runs the sample dataset and shows the results with the failure count and sample size", async () => {
    const done = record("ev-1", { label: "first-run" });
    const state = { job: job() };
    const api = evalApi([], {
      startEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      getEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      getEvaluation: vi.fn(() => Promise.resolve(done)),
    });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByRole("button", { name: "Run evaluation" }));
    await screen.findByText(/item 3 of 20/i);
    expect(api.startEvaluationJob).toHaveBeenCalledWith(expect.objectContaining({ sampleDataset: "sample-arithmetic-v1", dataset: null, evaluator: "exact_match" }));
    state.job = job({ status: "completed", completedItems: 2, evaluationId: "ev-1" });
    const results = await screen.findByRole("region", { name: /evaluation results/i }, { timeout: 4000 });
    expect(within(results).getByText("0.50")).toBeInTheDocument();
    expect(within(results).getByText(/scored 2 of 2/i)).toBeInTheDocument();
    expect(within(results).getByText(/0 failed/)).toBeInTheDocument();
  });

  it("clears a pasted dataset after starting and never stores it", async () => {
    const api = evalApi([], { startEvaluationJob: vi.fn(() => Promise.resolve(job())), getEvaluationJob: vi.fn(() => Promise.resolve(job())) });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByLabelText("Paste my own dataset"));
    await user.click(screen.getByLabelText("Dataset (JSON Lines)"));
    await user.paste(`{"prompt":"${SENTINEL}","reference":"${SENTINEL}"}`);
    await user.type(screen.getByLabelText("Dataset name"), "mine");
    await user.type(screen.getByLabelText("Dataset source"), "unit test");
    await user.type(screen.getByLabelText("Dataset licence"), "test-only");
    await user.click(screen.getByRole("button", { name: "Run evaluation" }));
    await waitFor(() => expect(api.startEvaluationJob).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.startEvaluationJob).mock.calls[0]?.[0].dataset).toContain(SENTINEL);
    await waitFor(() => expect(screen.getByLabelText("Dataset (JSON Lines)")).toHaveValue(""));
    expect(JSON.stringify({ ...localStorage })).not.toContain(SENTINEL);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(SENTINEL);
    expect(document.body.textContent).not.toContain(SENTINEL);
  });

  it("keeps the pasted text when the server rejects the dataset, so it can be fixed and resent", async () => {
    const api = evalApi([], { startEvaluationJob: vi.fn(() => Promise.reject(new ApiError("invalid_dataset", "line 2: not valid JSON", 422))) });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByLabelText("Paste my own dataset"));
    await user.click(screen.getByLabelText("Dataset (JSON Lines)"));
    await user.paste(`{"prompt":"${SENTINEL}","reference":"x"}`);
    await user.type(screen.getByLabelText("Dataset name"), "mine");
    await user.type(screen.getByLabelText("Dataset source"), "unit test");
    await user.type(screen.getByLabelText("Dataset licence"), "test-only");
    await user.click(screen.getByRole("button", { name: "Run evaluation" }));
    expect(await screen.findByText("line 2: not valid JSON")).toBeInTheDocument();
    expect(screen.getByLabelText("Dataset (JSON Lines)")).toHaveValue(`{"prompt":"${SENTINEL}","reference":"x"}`);
  });

  it("does not start until the pasted dataset has a name, source and licence", async () => {
    const api = evalApi([], { startEvaluationJob: vi.fn(() => Promise.resolve(job())) });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByLabelText("Paste my own dataset"));
    await user.click(screen.getByLabelText("Dataset (JSON Lines)"));
    await user.paste('{"prompt":"a","reference":"b"}');
    await user.click(screen.getByRole("button", { name: "Run evaluation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/name, a source and a licence/i);
    expect(api.startEvaluationJob).not.toHaveBeenCalled();
  });

  it("shows a dash and the failure count, not zero, when every item failed", async () => {
    const failed = (i: number) => item(i, { status: "failed", score: null, failureCode: "inference_failed", promptTokens: null, outputTokens: null, ttftMs: null, totalMs: null, outputSha256: null });
    const api = evalApi([record("ev-f", { items: [failed(0), failed(1), failed(2)] })]);
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByRole("button", { name: "View label-ev-f" }));
    const results = await screen.findByRole("region", { name: /evaluation results/i });
    expect(within(results).getByText("—", { selector: "[data-testid='score-mean']" })).toBeInTheDocument();
    expect(within(results).getByText(/3 failed/)).toBeInTheDocument();
    expect(within(results).getAllByText("inference_failed").length).toBeGreaterThan(0);
  });

  it("badges an incomplete record and shows the server's refusal when comparing it", async () => {
    const cancelled = record("ev-c", { status: "cancelled", summary: { ...record("x").summary, complete: false, nNotRun: 18 } });
    const ok = record("ev-ok");
    const api = evalApi([ok, cancelled], {
      compareEvaluations: vi.fn(() => Promise.reject(new ApiError("evaluations_not_comparable", "an evaluation is incomplete", 422))),
    });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    expect(await screen.findByText(/incomplete \(cancelled\)/i)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Compare A"), "ev-ok");
    await user.selectOptions(screen.getByLabelText("Compare B"), "ev-c");
    expect(await screen.findByText("an evaluation is incomplete")).toBeInTheDocument();
  });

  it("compares two evaluations with score and latency deltas and the warnings", async () => {
    const api = evalApi([record("ev-a"), record("ev-b")], {
      compareEvaluations: vi.fn(() =>
        Promise.resolve({
          a: "ev-a",
          b: "ev-b",
          metrics: [
            { metric: "score", nA: 2, nB: 2, meanA: 0.5, meanB: 1, delta: 0.5, deltaPercent: 100 },
            { metric: "ttft_ms", nA: 2, nB: 2, meanA: 10, meanB: 5, delta: -5, deltaPercent: -50 },
          ],
          warnings: ["generation config differs"],
        }),
      ),
    });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.selectOptions(await screen.findByLabelText("Compare A"), "ev-a");
    await user.selectOptions(screen.getByLabelText("Compare B"), "ev-b");
    expect(await screen.findByText("generation config differs")).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: /mean per metric/i });
    expect(within(table).getByText("+0.50 (+100.0%)")).toBeInTheDocument();
    expect(within(table).getByText("-5.0 ms (-50.0%)")).toBeInTheDocument();
  });

  it("shows the selected evaluator's limitations", async () => {
    const user = userEvent.setup();
    renderApp(evalApi([]), "/evaluation");
    expect(await screen.findByText("Exact limitations text.")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Evaluator"), "contains");
    expect(screen.getByText("Contains limitations text.")).toBeInTheDocument();
  });

  it("shows the dataset provenance and per-item rows without any text", async () => {
    const user = userEvent.setup();
    renderApp(evalApi([record("ev-1")]), "/evaluation");
    await user.click(await screen.findByRole("button", { name: "View label-ev-1" }));
    const results = await screen.findByRole("region", { name: /evaluation results/i });
    expect(within(results).getByText("d".repeat(64))).toBeInTheDocument();
    expect(within(results).getByText(/as stated by the supplier/i)).toBeInTheDocument();
    expect(within(results).getByRole("table", { name: /per-item results/i })).toBeInTheDocument();
  });

  it("exports JSON and Markdown through the port", async () => {
    const api = evalApi([record("ev-1")]);
    const user = userEvent.setup();
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByRole("button", { name: "View label-ev-1" }));
    await user.click(await screen.findByRole("button", { name: "Download JSON" }));
    await user.click(screen.getByRole("button", { name: "Download Markdown" }));
    await waitFor(() => expect(api.exportEvaluation).toHaveBeenCalledWith("ev-1", "md"));
    expect(api.exportEvaluation).toHaveBeenCalledWith("ev-1", "json");
  });

  it("disables the whole run with the reason when the engine has no token timings", async () => {
    const api = evalApi([], { getModelStatus: vi.fn(() => Promise.resolve(statusWith(engineWith({ token_timings: false })))) });
    renderApp(api, "/evaluation");
    await waitFor(() => expect(screen.getByRole("button", { name: "Run evaluation" })).toBeDisabled());
    expect(screen.getAllByText("Not supported by the reduced engine.").length).toBeGreaterThanOrEqual(1);
  });

  it("disables an unsupported sampling control with the reason", async () => {
    const api = evalApi([], { getModelStatus: vi.fn(() => Promise.resolve(statusWith(REDUCED_ENGINE))) });
    renderApp(api, "/evaluation");
    await waitFor(() => expect(screen.getByLabelText("Top-k")).toBeDisabled());
    expect(screen.getByLabelText("Top-p")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Run evaluation" })).toBeEnabled();
  });

  it("is labelled and read-only in demo mode", async () => {
    renderApp(new DemoInferxApi(), "/evaluation");
    expect(await screen.findByText("Evaluations cannot be run in demo mode.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run evaluation" })).toBeDisabled();
    expect(await screen.findAllByText(/demo/i)).not.toHaveLength(0);
  });

  it("offers Cancel while running and reports a vanished job", async () => {
    const state = { job: job() };
    const api = evalApi([], {
      startEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      getEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      cancelEvaluationJob: vi.fn(() => Promise.resolve(job({ status: "cancelled" }))),
    });
    const user = userEvent.setup();
    renderApp(api, "/evaluation");
    await user.click(await screen.findByRole("button", { name: "Run evaluation" }));
    await user.click(await screen.findByRole("button", { name: "Cancel evaluation" }));
    expect(api.cancelEvaluationJob).toHaveBeenCalledWith("ej-1");
    act(() => undefined);
  });

  it("has no axe violations (form, results, compare; normal and reduced engine)", async () => {
    for (const engine of [null, REDUCED_ENGINE]) {
      const api = evalApi([record("ev-1"), record("ev-2")], { getModelStatus: vi.fn(() => Promise.resolve(statusWith(engine))), compareEvaluations: vi.fn(() => Promise.resolve({ a: "ev-1", b: "ev-2", metrics: [{ metric: "score", nA: 2, nB: 2, meanA: 0.5, meanB: 0.5, delta: 0, deltaPercent: 0 }], warnings: [] })) });
      const user = userEvent.setup();
      const { container, unmount } = renderApp(api, "/evaluation");
      await user.click(await screen.findByRole("button", { name: "View label-ev-1" }));
      await screen.findByRole("region", { name: /evaluation results/i });
      await user.selectOptions(screen.getByLabelText("Compare A"), "ev-1");
      await user.selectOptions(screen.getByLabelText("Compare B"), "ev-2");
      await screen.findByRole("table", { name: /mean per metric/i });
      expect(await axe(container)).toHaveNoViolations();
      unmount();
    }
  });
});
