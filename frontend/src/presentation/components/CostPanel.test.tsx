import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiProvider } from "../../application/api-context";
import { ApiError } from "../../domain/api-error";
import type { CostResult } from "../../domain/regression";
import { makeApi } from "../../test/fake-api";
import { testQueryClient } from "../../test/render-app";
import { CostPanel } from "./CostPanel";

const RESULT: CostResult = {
  benchmarkId: "b1",
  estimate: true,
  hourlyPrice: 3.6,
  currency: "USD",
  nObservations: 5,
  meanDecodeTps: 100,
  meanTotalMs: 2000,
  costPerMillionOutputTokens: 10,
  costPerRequest: 0.002,
  assumptions: ["The machine is billed only for this workload.", "Model load time, idle time, storage and network are not included."],
  environment: { device: "cpu", engine: "transformers" },
};

function show(api: ReturnType<typeof makeApi>, disabledReason: string | null = null) {
  return render(
    <QueryClientProvider client={testQueryClient()}>
      <ApiProvider api={api}>
        <CostPanel benchmarkId="b1" disabledReason={disabledReason} />
      </ApiProvider>
    </QueryClientProvider>,
  );
}

describe("CostPanel", () => {
  it("shows the estimate with every assumption and the label 'Estimate'", async () => {
    const estimateCost = vi.fn(() => Promise.resolve(RESULT));
    const user = userEvent.setup();
    show(makeApi({ estimateCost }));
    await user.type(screen.getByRole("textbox", { name: "Hourly price" }), "3.6");
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(await screen.findByText("Estimate, not a measurement")).toBeInTheDocument();
    expect(estimateCost).toHaveBeenCalledWith("b1", 3.6, "USD");
    expect(screen.getByText("10.0000 USD")).toBeInTheDocument();
    expect(screen.getByText("0.002000 USD")).toBeInTheDocument();
    for (const a of RESULT.assumptions) expect(screen.getByText(a)).toBeInTheDocument();
    expect(screen.getByText(/Measured on: device cpu, engine transformers/)).toBeInTheDocument();
  });

  it("validates the price and the currency before calling the API", async () => {
    const estimateCost = vi.fn(() => Promise.resolve(RESULT));
    const user = userEvent.setup();
    show(makeApi({ estimateCost }));
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(screen.getByRole("alert")).toHaveTextContent("hourly price greater than 0");
    await user.type(screen.getByRole("textbox", { name: "Hourly price" }), "2");
    const currency = screen.getByRole("textbox", { name: "Currency" });
    await user.clear(currency);
    await user.type(currency, "us");
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(screen.getByRole("alert")).toHaveTextContent("three capital letters");
    expect(estimateCost).not.toHaveBeenCalled();
  });

  it("shows a dash when a value is missing", async () => {
    const result = { ...RESULT, costPerMillionOutputTokens: null, meanDecodeTps: null };
    const user = userEvent.setup();
    show(makeApi({ estimateCost: vi.fn(() => Promise.resolve(result)) }));
    await user.type(screen.getByRole("textbox", { name: "Hourly price" }), "1");
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(await screen.findByText("Per million output tokens")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
  });

  it("shows API errors, including a record that did not complete", async () => {
    const estimateCost = vi.fn(() => Promise.reject(new ApiError("benchmark_not_completed", "only a completed benchmark can be used", 422, "req-3")));
    const user = userEvent.setup();
    show(makeApi({ estimateCost }));
    await user.type(screen.getByRole("textbox", { name: "Hourly price" }), "1");
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("only a completed benchmark can be used");
  });

  it("is disabled with the reason it is given", () => {
    show(makeApi(), "Regression checks and cost estimates are unavailable in demo mode.");
    expect(screen.getByText(/unavailable in demo mode/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Estimate cost" })).toBeDisabled();
  });

  it("does not show an estimate for another record after the selection changes", async () => {
    const api = makeApi({ estimateCost: vi.fn(() => Promise.resolve(RESULT)) });
    const client = testQueryClient();
    const tree = (id: string) => (
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <CostPanel benchmarkId={id} disabledReason={null} />
        </ApiProvider>
      </QueryClientProvider>
    );
    const user = userEvent.setup();
    const view = render(tree("b1"));
    await user.type(screen.getByRole("textbox", { name: "Hourly price" }), "3.6");
    await user.click(screen.getByRole("button", { name: "Estimate cost" }));
    expect(await screen.findByText("Estimate, not a measurement")).toBeInTheDocument();
    view.rerender(tree("b9"));
    expect(screen.queryByText("Estimate, not a measurement")).not.toBeInTheDocument();
  });
});
