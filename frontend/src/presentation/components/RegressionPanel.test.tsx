import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiProvider } from "../../application/api-context";
import { ApiError } from "../../domain/api-error";
import type { MetricJudgement, RegressionResult } from "../../domain/regression";
import { makeApi } from "../../test/fake-api";
import { testQueryClient } from "../../test/render-app";
import { RegressionPanel } from "./RegressionPanel";

const judged = (metric: MetricJudgement["metric"], verdict: MetricJudgement["verdict"], over: Partial<MetricJudgement> = {}): MetricJudgement => ({
  metric,
  direction: metric === "decode_tps" ? "higher" : "lower",
  nBaseline: 20,
  nCandidate: 18,
  medianBaseline: 100,
  medianCandidate: 130,
  difference: 30,
  differencePercent: 30,
  intervalLow: 22.5,
  intervalHigh: 37.25,
  verdict,
  ...over,
});

const RESULT: RegressionResult = {
  baselineName: "main",
  baselineId: "b1",
  candidateId: "b2",
  tolerancePercent: 5,
  method: "bootstrap difference of medians, percentile interval",
  confidence: 0.95,
  resamples: 2000,
  comparable: true,
  reasons: [],
  warnings: ["environment differs"],
  metrics: [judged("total_ms", "regression"), judged("ttft_ms", "no_detectable_change"), judged("tpot_ms", "insufficient_data", { medianBaseline: null, medianCandidate: null, difference: null, differencePercent: null, intervalLow: null, intervalHigh: null, nBaseline: 3 }), judged("decode_tps", "improvement")],
};

function show(api: ReturnType<typeof makeApi>, disabledReason: string | null = null) {
  return render(
    <QueryClientProvider client={testQueryClient()}>
      <ApiProvider api={api}>
        <RegressionPanel benchmarkId="b2" disabledReason={disabledReason} />
      </ApiProvider>
    </QueryClientProvider>,
  );
}

async function pickMain(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole("option", { name: "main" }); // the list loads after the first render
  await user.selectOptions(screen.getByRole("combobox", { name: "Baseline" }), "main");
}

const baseline = { name: "main", benchmarkId: "b1", createdAt: new Date("2026-12-22T09:00:00Z") };

describe("RegressionPanel", () => {
  it("checks the record against the chosen baseline and shows verdicts, interval, counts and method", async () => {
    const checkRegression = vi.fn(() => Promise.resolve(RESULT));
    const api = makeApi({ listBaselines: vi.fn(() => Promise.resolve([baseline])), checkRegression });
    const user = userEvent.setup();
    show(api);
    await pickMain(user);
    await user.click(screen.getByRole("button", { name: "Check against baseline" }));
    expect(await screen.findByText("Regression")).toBeInTheDocument();
    expect(checkRegression).toHaveBeenCalledWith("main", "b2", 5);
    for (const text of ["Improvement", "No detectable change", "Not enough data", "22.50 to 37.25", "20 / 18", "3 / 18", "environment differs"]) {
      expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    }
    expect(screen.getByText(/bootstrap difference of medians, percentile interval; 95% interval, 2000 resamples; tolerance 5%/)).toBeInTheDocument();
  });

  it("sends the tolerance the user typed and refuses an out-of-range one", async () => {
    const checkRegression = vi.fn(() => Promise.resolve(RESULT));
    const api = makeApi({ listBaselines: vi.fn(() => Promise.resolve([baseline])), checkRegression });
    const user = userEvent.setup();
    show(api);
    await pickMain(user);
    const tolerance = screen.getByRole("textbox", { name: "Tolerance (%)" });
    await user.clear(tolerance);
    await user.type(tolerance, "250");
    expect(screen.getByRole("button", { name: "Check against baseline" })).toBeDisabled();
    expect(screen.getByText("Tolerance must be a number from 0 to 100.")).toBeInTheDocument();
    await user.clear(tolerance);
    await user.type(tolerance, "0");
    await user.click(screen.getByRole("button", { name: "Check against baseline" }));
    await waitFor(() => expect(checkRegression).toHaveBeenCalledWith("main", "b2", 0));
  });

  it("explains why records are not comparable and shows no table", async () => {
    const result = { ...RESULT, comparable: false, reasons: ["model differs"], metrics: [] };
    const api = makeApi({ listBaselines: vi.fn(() => Promise.resolve([baseline])), checkRegression: vi.fn(() => Promise.resolve(result)) });
    const user = userEvent.setup();
    show(api);
    await pickMain(user);
    await user.click(screen.getByRole("button", { name: "Check against baseline" }));
    expect(await screen.findByText("model differs")).toBeInTheDocument();
    expect(screen.getByText("These records cannot be compared")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("saves this record as a baseline, refreshes the picker and selects it", async () => {
    let saved = false;
    const putBaseline = vi.fn(() => {
      saved = true;
      return Promise.resolve({ ...baseline, name: "nightly", benchmarkId: "b2" });
    });
    const api = makeApi({
      listBaselines: vi.fn(() => Promise.resolve(saved ? [{ ...baseline, name: "nightly" }] : [])),
      putBaseline,
    });
    const user = userEvent.setup();
    show(api);
    await user.type(await screen.findByRole("textbox", { name: "Baseline name" }), "nightly");
    await user.click(screen.getByRole("button", { name: "Save this record as baseline" }));
    expect(putBaseline).toHaveBeenCalledWith("nightly", "b2");
    expect(await screen.findByRole("option", { name: "nightly" })).toBeInTheDocument();
    expect(screen.getByText("Saved baseline “nightly”.")).toBeInTheDocument();
  });

  it("does not offer to save a name the API would refuse", async () => {
    const api = makeApi({ listBaselines: vi.fn(() => Promise.resolve([])) });
    const user = userEvent.setup();
    show(api);
    await user.type(await screen.findByRole("textbox", { name: "Baseline name" }), "bad name");
    expect(screen.getByRole("button", { name: "Save this record as baseline" })).toBeDisabled();
  });

  it("shows API errors as plain text with the request ID", async () => {
    const api = makeApi({
      listBaselines: vi.fn(() => Promise.resolve([baseline])),
      checkRegression: vi.fn(() => Promise.reject(new ApiError("baseline_not_found", "baseline not found", 404, "req-9"))),
    });
    const user = userEvent.setup();
    show(api);
    await pickMain(user);
    await user.click(screen.getByRole("button", { name: "Check against baseline" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("baseline not found");
    expect(screen.getByText("Request ID: req-9")).toBeInTheDocument();
  });

  it("is disabled with the reason it is given", async () => {
    show(makeApi(), "Regression checks and cost estimates are unavailable in demo mode.");
    expect(await screen.findByText(/unavailable in demo mode/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save this record as baseline" })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: "Baseline" })).toBeDisabled();
  });

  it("does not show a verdict for another record after the selection changes", async () => {
    const api = makeApi({ listBaselines: vi.fn(() => Promise.resolve([baseline])), checkRegression: vi.fn(() => Promise.resolve(RESULT)) });
    const tree = (id: string) => (
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <RegressionPanel benchmarkId={id} disabledReason={null} />
        </ApiProvider>
      </QueryClientProvider>
    );
    const client = testQueryClient();
    const user = userEvent.setup();
    const view = render(tree("b2"));
    await pickMain(user);
    await user.click(screen.getByRole("button", { name: /check against baseline/i }));
    expect(await screen.findByText("Regression")).toBeInTheDocument();
    view.rerender(tree("b3"));
    expect(screen.queryByText("Regression")).not.toBeInTheDocument();
  });
});
