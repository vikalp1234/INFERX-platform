import { render, screen } from "@testing-library/react";
import { axe } from "vitest-axe";
import { describe, expect, it } from "vitest";
import { MODEL_STATES } from "../../domain/model";
import { MetricDefinitions } from "./MetricDefinitions";
import { MetricValue } from "./MetricValue";
import { StateBadge } from "./StateBadge";

describe("MetricValue", () => {
  it("shows the value, unit and provenance badge", () => {
    render(<MetricValue metric={{ value: 76.74, provenance: "measured" }} unit="ms" label="TTFT" />);
    expect(screen.getByText("76.7 ms")).toBeInTheDocument();
    expect(screen.getByText("measured")).toBeInTheDocument();
  });

  it.each(["measured", "derived", "demo"] as const)("always renders a %s badge", (provenance) => {
    render(<MetricValue metric={{ value: 1, provenance }} unit="ms" label="x" />);
    expect(screen.getByText(provenance)).toBeInTheDocument();
  });

  it("explains a null TPOT as needing two tokens, never zero", () => {
    render(<MetricValue metric={{ value: null, provenance: "demo" }} unit="ms" label="TPOT" needsTwoTokens />);
    expect(screen.getByText("n/a (needs ≥ 2 output tokens)")).toBeInTheDocument();
    expect(screen.queryByText(/^0/)).not.toBeInTheDocument();
    expect(screen.getByText("demo")).toBeInTheDocument();
  });

  it("renders plain n/a for other null metrics and NaN", () => {
    render(
      <>
        <MetricValue metric={{ value: null, provenance: "measured" }} unit="ms" label="TTFT" />
        <MetricValue metric={{ value: Number.NaN, provenance: "measured" }} unit="ms" label="Total" />
      </>,
    );
    expect(screen.getAllByText("n/a")).toHaveLength(2);
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument();
  });
});

describe("StateBadge", () => {
  it.each([...MODEL_STATES, "unknown"] as const)("labels %s", (state) => {
    render(<StateBadge state={state} />);
    expect(screen.getByText(new RegExp(`^${state}$`, "i"))).toBeInTheDocument();
  });
});

describe("MetricDefinitions", () => {
  it("defines all four metrics and the request-start boundary, accessibly", async () => {
    const { container } = render(<MetricDefinitions />);
    for (const term of ["TTFT", "TPOT", "Decode TPS", "Total"]) expect(screen.getByText(term)).toBeInTheDocument();
    expect(screen.getByText(/includes tokenization/i)).toBeInTheDocument();
    expect(screen.getByText(/excludes (any )?(wait|waiting)/i)).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});
