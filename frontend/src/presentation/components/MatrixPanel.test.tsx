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

const reference: MatrixVariant = { precision: "float32", status: "completed", resolvedDtype: "float32", benchmarkId: "r", errorCode: null, agreement: null, deterministic: true, speed: null };
const fast: MatrixVariant = {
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
  precision: "int8_dynamic",
  status: "completed",
  resolvedDtype: "int8 dynamic (Linear layers), qnnpack",
  benchmarkId: "v2",
  errorCode: null,
  agreement: { exactMatch: false, commonPrefixTokens: 4, outputTokens: 16, referenceTokens: 16, positionAgreement: 0.5 },
  deterministic: true,
  speed: speed("no_detectable_change", 100),
};
const failed: MatrixVariant = { precision: "float16", status: "failed", resolvedDtype: null, benchmarkId: null, errorCode: "model_load_failed", agreement: null, deterministic: null, speed: null };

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
});
