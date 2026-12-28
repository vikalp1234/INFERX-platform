import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiProvider } from "../../application/api-context";
import { ApiError } from "../../domain/api-error";
import type { MatrixResult, MatrixVariant } from "../../domain/matrix";
import type { MetricJudgement } from "../../domain/regression";
import { engineWith, makeApi, statusWith } from "../../test/fake-api";
import { testQueryClient } from "../../test/render-app";
import { MatrixPanel } from "./MatrixPanel";

const judged = (metric: MetricJudgement["metric"], verdict: MetricJudgement["verdict"], median: number, over: Partial<MetricJudgement> = {}): MetricJudgement => ({
  metric,
  direction: metric === "decode_tps" ? "higher" : "lower",
  nBaseline: 5,
  nCandidate: 5,
  medianBaseline: 100,
  medianCandidate: median,
  difference: median - 100,
  differencePercent: median - 100,
  intervalLow: median - 105,
  intervalHigh: median - 95,
  verdict,
  ...over,
});

const speed = (verdict: MetricJudgement["verdict"], median: number) => (["ttft_ms", "tpot_ms", "total_ms", "decode_tps"] as const).map((m) => judged(m, verdict, median));

const medians = (n: number | null) => ({ ttft_ms: n, tpot_ms: n, total_ms: n, decode_tps: n });
const reference: MatrixVariant = { medians: medians(100), lengthsDiffer: null, precision: "float32", status: "completed", resolvedDtype: "float32", benchmarkId: "r", errorCode: null, agreement: null, deterministic: true, speed: null };
const fast: MatrixVariant = {
  medians: medians(50),
  lengthsDiffer: false,
  precision: "bfloat16",
  status: "completed",
  resolvedDtype: "bfloat16",
  benchmarkId: "v1",
  errorCode: null,
  agreement: { exactMatch: true, commonPrefixTokens: 16, outputTokens: 16, referenceTokens: 16, positionAgreement: 1 },
  deterministic: true,
  speed: speed("improvement", 50),
};
const lossy: MatrixVariant = {
  medians: medians(100),
  lengthsDiffer: false,
  precision: "int8_dynamic",
  status: "completed",
  resolvedDtype: "int8 dynamic (Linear layers), qnnpack",
  benchmarkId: "v2",
  errorCode: null,
  agreement: { exactMatch: false, commonPrefixTokens: 4, outputTokens: 16, referenceTokens: 16, positionAgreement: 0.5 },
  deterministic: true,
  speed: speed("no_detectable_change", 100),
};
const failed: MatrixVariant = { medians: null, lengthsDiffer: null, precision: "float16", status: "failed", resolvedDtype: null, benchmarkId: null, errorCode: "model_load_failed", agreement: null, deterministic: null, speed: null };

const matrix = (over: Partial<MatrixResult> = {}): MatrixResult => ({
  matrixId: "m1",
  status: "completed",
  createdAt: new Date("2026-12-22T09:00:00Z"),
  finishedAt: new Date("2026-12-22T09:05:00Z"),
  errorCode: null,
  promptSha256: "a".repeat(64),
  promptChars: 5,
  config: {},
  variants: [reference, fast, lossy, failed],
  ...over,
});

const ENGINE = { ...engineWith({}), precisions: ["checkpoint", "float32", "bfloat16", "float16", "int8_dynamic"] };

function show(api: ReturnType<typeof makeApi>, disabledReason: string | null = null) {
  return render(
    <QueryClientProvider client={testQueryClient()}>
      <ApiProvider api={api}>
        <MatrixPanel disabledReason={disabledReason} />
      </ApiProvider>
    </QueryClientProvider>,
  );
}

const withEngine = (over: Parameters<typeof makeApi>[0] = {}) => makeApi({ getModelStatus: vi.fn(() => Promise.resolve(statusWith(ENGINE))), ...over });

async function fillAndRun(user: ReturnType<typeof userEvent.setup>, names: string[] = ["bfloat16"]) {
  await user.type(screen.getByRole("textbox", { name: "Matrix prompt" }), "The capital of France is");
  for (const name of names) await user.click(await screen.findByRole("checkbox", { name }));
  await user.click(screen.getByRole("button", { name: "Run matrix" }));
}

describe("MatrixPanel", () => {
  it("offers only the precisions the engine reports, with float32 shown as the fixed reference", async () => {
    show(withEngine({ getModelStatus: vi.fn(() => Promise.resolve(statusWith({ ...ENGINE, precisions: ["float32", "bfloat16"] }))) }));
    expect(await screen.findByRole("checkbox", { name: "bfloat16" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "float16" })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "float32" })).not.toBeInTheDocument();
    expect(screen.getByText(/float32 is always run first as the reference/i)).toBeInTheDocument();
  });

  it("keeps Run disabled until a prompt and a valid number of precisions are chosen", async () => {
    const user = userEvent.setup();
    show(withEngine());
    const run = screen.getByRole("button", { name: "Run matrix" });
    expect(run).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Matrix prompt" }), "hello");
    expect(run).toBeDisabled();
    await user.click(await screen.findByRole("checkbox", { name: "bfloat16" }));
    expect(run).toBeEnabled();
  });

  it("starts the matrix with the chosen settings and shows the finished table", async () => {
    const startMatrix = vi.fn(() => Promise.resolve(matrix({ status: "running", variants: [{ ...reference, status: "running" }, { ...fast, status: "pending" }] })));
    const getMatrix = vi.fn(() => Promise.resolve(matrix()));
    const user = userEvent.setup();
    show(withEngine({ startMatrix, getMatrix }));
    await fillAndRun(user, ["bfloat16", "int8_dynamic"]);
    expect(startMatrix).toHaveBeenCalledWith({ prompt: "The capital of France is", maxNewTokens: 16, warmupRuns: 1, measuredRuns: 5, precisions: ["bfloat16", "int8_dynamic"] });
    const table = await screen.findByRole("table", { name: /precision matrix/i });
    const row = (name: string) => within(table).getByRole("row", { name: new RegExp(`^${name}`) });
    expect(within(row("float32")).getByText("float32 (reference)")).toBeInTheDocument();
    expect(within(row("bfloat16")).getByText("Improvement")).toBeInTheDocument();
    expect(within(row("bfloat16")).getByText("identical to float32 (16 tokens)")).toBeInTheDocument();
    expect(within(row("int8_dynamic")).getByText("No detectable change")).toBeInTheDocument();
    expect(within(row("int8_dynamic")).getByText("same first 4 of 16 tokens; 50% of positions agree")).toBeInTheDocument();
    expect(within(row("int8_dynamic")).getByText(/int8 dynamic \(Linear layers\), qnnpack/)).toBeInTheDocument();
    expect(screen.getByText(/not accuracy/i)).toBeInTheDocument();
  });

  it("shows a failed variant's code instead of numbers", async () => {
    const user = userEvent.setup();
    show(withEngine({ startMatrix: vi.fn(() => Promise.resolve(matrix())), getMatrix: vi.fn(() => Promise.resolve(matrix())) }));
    await fillAndRun(user);
    const row = await screen.findByRole("row", { name: /^float16/ });
    expect(within(row).getByText(/model_load_failed/)).toBeInTheDocument();
  });

  it("shows progress per variant and cancels a running matrix", async () => {
    const running = matrix({ status: "running", finishedAt: null, variants: [{ ...reference, status: "completed" }, { ...fast, status: "running", agreement: null, speed: null }, { ...lossy, status: "pending", agreement: null, speed: null }] });
    const cancelMatrix = vi.fn(() => Promise.resolve({ ...running, status: "cancelled" as const }));
    const user = userEvent.setup();
    show(withEngine({ startMatrix: vi.fn(() => Promise.resolve(running)), getMatrix: vi.fn(() => Promise.resolve(running)), cancelMatrix }));
    await fillAndRun(user);
    const cancel = await screen.findByRole("button", { name: "Cancel matrix" });
    expect(within(screen.getByRole("row", { name: /bfloat16/ })).getByText("running")).toBeInTheDocument();
    expect(within(screen.getByRole("row", { name: /int8_dynamic/ })).getByText("pending")).toBeInTheDocument();
    await user.click(cancel);
    expect(cancelMatrix).toHaveBeenCalledWith("m1");
  });

  it("shows an API error through the alert", async () => {
    const user = userEvent.setup();
    show(withEngine({ startMatrix: vi.fn(() => Promise.reject(new ApiError("matrix_unavailable", "A precision matrix needs benchmark jobs in a worker process.", 422))) }));
    await fillAndRun(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(/worker process/i);
  });

  it("is disabled in demo mode with the reason shown", async () => {
    show(withEngine(), "Unavailable in demo mode.");
    expect(screen.getByText("Unavailable in demo mode.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run matrix" })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "Matrix prompt" })).toBeDisabled();
  });

  it("shows the second matrix, not the first, after another run is started", async () => {
    const first = matrix({ matrixId: "m1", variants: [reference, fast] });
    const second = matrix({ matrixId: "m2", variants: [reference, { ...lossy }] });
    const startMatrix = vi.fn().mockResolvedValueOnce(first).mockResolvedValueOnce(second);
    const getMatrix = vi.fn((id: string) => Promise.resolve(id === "m1" ? first : second));
    const user = userEvent.setup();
    show(withEngine({ startMatrix, getMatrix }));
    await fillAndRun(user);
    await screen.findByText("Improvement");
    await user.click(screen.getByRole("button", { name: "Run matrix" }));
    await waitFor(() => expect(screen.queryByText("Improvement")).not.toBeInTheDocument());
    expect(await screen.findByText("No detectable change")).toBeInTheDocument();
  });

  it("picks up a matrix that is already running after a reload, so it can be watched and cancelled", async () => {
    const running = matrix({ status: "running", finishedAt: null, variants: [reference, { ...fast, status: "running", agreement: null, speed: null }] });
    const cancelMatrix = vi.fn(() => Promise.resolve({ ...running, status: "cancelled" as const }));
    const user = userEvent.setup();
    show(withEngine({ listMatrices: vi.fn(() => Promise.resolve([running])), getMatrix: vi.fn(() => Promise.resolve(running)), cancelMatrix }));
    await user.click(await screen.findByRole("button", { name: "Cancel matrix" }));
    expect(cancelMatrix).toHaveBeenCalledWith("m1");
  });

  it("reopens an earlier matrix and deletes it", async () => {
    let stored = [matrix()]; // the server keeps it until it is deleted
    const deleteMatrix = vi.fn(() => {
      stored = [];
      return Promise.resolve();
    });
    const listMatrices = vi.fn(() => Promise.resolve(stored));
    const user = userEvent.setup();
    show(withEngine({ listMatrices, getMatrix: vi.fn(() => Promise.resolve(matrix())), deleteMatrix }));
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await screen.findByRole("option", { name: /completed/ });
    await user.selectOptions(screen.getByRole("combobox", { name: "Earlier matrices" }), "m1");
    await screen.findByRole("table", { name: /precision matrix/i });
    await user.click(screen.getByRole("button", { name: "Delete matrix" }));
    expect(deleteMatrix).not.toHaveBeenCalled(); // it asks first: the agreement numbers cannot be recomputed
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
    expect(deleteMatrix).toHaveBeenCalledWith("m1");
    await waitFor(() => expect(screen.queryByRole("table")).not.toBeInTheDocument());
  });

  const open = async (shown: MatrixResult) => {
    const user = userEvent.setup();
    show(withEngine({ startMatrix: vi.fn(() => Promise.resolve(shown)), getMatrix: vi.fn(() => Promise.resolve(shown)) }));
    await fillAndRun(user);
    await screen.findByRole("table", { name: /precision matrix/i });
  };
  const rowOf = (name: string) => screen.getByRole("row", { name: new RegExp(`^${name}`) });

  it("shows medians even when there are too few runs to judge", async () => {
    const few = { ...fast, medians: medians(42), speed: null };
    await open(matrix({ variants: [{ ...reference, medians: medians(84) }, few] }));
    expect(within(rowOf("float32")).getAllByText("84.00")).toHaveLength(4);
    expect(within(rowOf("bfloat16")).getAllByText("42.00")).toHaveLength(4);
  });

  it("says total time is not compared when the output lengths differ", async () => {
    const short = { ...lossy, lengthsDiffer: true, speed: speed("improvement", 20).filter((j) => j.metric !== "total_ms") };
    await open(matrix({ variants: [reference, short] }));
    const row = within(rowOf("int8_dynamic"));
    expect(row.getByText("Not compared: output length differs")).toBeInTheDocument();
    expect(row.getByText("Time per token: Improvement")).toBeInTheDocument();
  });

  it("flags output that differed between runs", async () => {
    await open(matrix({ variants: [reference, { ...lossy, deterministic: false }] }));
    expect(within(rowOf("int8_dynamic")).getByText(/differed between runs/i)).toBeInTheDocument();
  });

  it("says the speed verdict comes when the matrix finishes", async () => {
    await open(matrix({ status: "running", variants: [reference, { ...fast, speed: null }, { ...lossy, status: "running", agreement: null, speed: null, medians: null }] }));
    expect(within(rowOf("bfloat16")).getByText("Judged when the matrix finishes")).toBeInTheDocument();
  });

  const older = () => matrix({ matrixId: "m0", variants: [reference, fast] });
  const busy = () => matrix({ status: "running", finishedAt: null, variants: [reference, { ...fast, status: "running", agreement: null, speed: null }] });

  it("keeps the running matrix in reach while an earlier one is shown", async () => {
    const listMatrices = vi.fn(() => Promise.resolve([busy(), older()]));
    const user = userEvent.setup();
    show(withEngine({ listMatrices, getMatrix: vi.fn((id: string) => Promise.resolve(id === "m1" ? busy() : older())) }));
    await screen.findByRole("button", { name: "Cancel matrix" });
    await user.type(screen.getByRole("textbox", { name: "Matrix prompt" }), "hi");
    await user.click(await screen.findByRole("checkbox", { name: "bfloat16" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Earlier matrices" }), "m0");
    expect(screen.getByRole("button", { name: "Run matrix" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Show running matrix" }));
    expect(await screen.findByRole("button", { name: "Cancel matrix" })).toBeInTheDocument();
  });

  it("keeps refreshing the list while a matrix is running", async () => {
    const listMatrices = vi.fn(() => Promise.resolve([busy()]));
    show(withEngine({ listMatrices, getMatrix: vi.fn(() => Promise.resolve(busy())) }));
    await waitFor(() => expect(listMatrices.mock.calls.length).toBeGreaterThanOrEqual(3), { timeout: 5000 });
  }, 8000);

  const deleteShown = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(await screen.findByRole("button", { name: "Delete matrix" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
  };
  const pickShown = async (user: ReturnType<typeof userEvent.setup>) => {
    await screen.findByRole("option", { name: /completed/ });
    await user.selectOptions(screen.getByRole("combobox", { name: "Earlier matrices" }), "m1");
    await screen.findByRole("table", { name: /precision matrix/i });
  };

  it("removes a matrix that was already deleted elsewhere", async () => {
    const deleteMatrix = vi.fn(() => Promise.reject(new ApiError("matrix_not_found", "matrix not found", 404)));
    const user = userEvent.setup();
    show(withEngine({ listMatrices: vi.fn(() => Promise.resolve([matrix()])), getMatrix: vi.fn(() => Promise.resolve(matrix())), deleteMatrix }));
    await pickShown(user);
    await deleteShown(user);
    await waitFor(() => expect(screen.queryByRole("table")).not.toBeInTheDocument());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not bring a deleted matrix back when the list cannot be refreshed", async () => {
    const stale = vi.fn().mockResolvedValueOnce([busy()]).mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    show(withEngine({ listMatrices: stale, getMatrix: vi.fn(() => Promise.resolve(matrix())) }));
    await deleteShown(user);
    await waitFor(() => expect(screen.queryByRole("table")).not.toBeInTheDocument());
  });

  it("shows a started matrix without waiting for the list to refresh", async () => {
    const listMatrices = vi
      .fn()
      .mockResolvedValueOnce([])
      .mockReturnValue(new Promise(() => undefined));
    const user = userEvent.setup();
    show(withEngine({ listMatrices, startMatrix: vi.fn(() => Promise.resolve(busy())), getMatrix: vi.fn(() => Promise.resolve(busy())) }));
    await fillAndRun(user);
    expect(await screen.findByRole("button", { name: "Cancel matrix" })).toBeInTheDocument();
  });
});
