import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef } from "react";
import { describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DEMO_EXPERIMENT_RESULTS } from "../../adapters/demo/fixtures";
import type { ExperimentResults } from "../../domain/experiment";
import { ExperimentResultsView } from "./ExperimentResultsView";

const evil = "<img src=x onerror=alert(1)>";
const base = (kind: "context_sweep" | "repeat", live = true): ExperimentResults => {
  const r = DEMO_EXPERIMENT_RESULTS.find((x) => x.experiment.kind === kind)!;
  if (!live) return r;
  return {
    ...r,
    experiment: { ...r.experiment, source: "live" },
    points: r.points.map((p) => ({ ...p, benchmark: { ...p.benchmark, source: "live" as const } })),
  };
};
const sweep = () => base("context_sweep");
const repeat = () => base("repeat");

function view(results: ExperimentResults, over: Partial<Parameters<typeof ExperimentResultsView>[0]> = {}) {
  const props = { results, demo: false, canDelete: true, deleteReason: null, onDelete: vi.fn(), deleteRef: createRef<HTMLButtonElement>(), getReport: vi.fn(() => Promise.resolve({ filename: "r.md", mime: "text/markdown", content: "# r" })), ...over };
  return { ...render(<ExperimentResultsView {...props} />), props };
}

describe("ExperimentResultsView", () => {
  it("shows warnings and run status before any table or chart", () => {
    const r = sweep();
    r.run = { ...r.run, status: "cancelled", pointsDone: 2 };
    r.warnings = ["point 3 stopped early", "environment differs"];
    const { container } = view(r);
    const warn = screen.getByRole("region", { name: "Warnings and run status" });
    expect(within(warn).getByText("point 3 stopped early")).toBeInTheDocument();
    expect(within(warn).getByText("environment differs")).toBeInTheDocument();
    expect(within(warn).getByText(/Run cancelled: 2 of 5 points/)).toBeInTheDocument();
    const order = Array.from(container.querySelectorAll('section[aria-label="Warnings and run status"], table')).map((n) => n.tagName + (n.getAttribute("aria-label") ?? ""));
    expect(order[0]).toBe("SECTIONWarnings and run status");
  });

  it("explains an interrupted run as a server restart", () => {
    const r = sweep();
    r.run = { ...r.run, status: "failed", errorCode: "interrupted", pointsDone: 1 };
    view(r);
    expect(screen.getByText(/The server restarted during this run/)).toBeInTheDocument();
  });

  it("says there are no warnings when the list is empty", () => {
    view({ ...repeat(), warnings: [] });
    expect(screen.getByText("No warnings.")).toBeInTheDocument();
  });

  it("lists per-point facts with provenance badges (measured live, derived KV)", () => {
    view(sweep());
    const table = screen.getByRole("table", { name: "Points" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(6);
    expect(within(rows[4]!).getByText(/3 of 20/)).toBeInTheDocument();
    expect(within(rows[1]!).getByText("derived")).toBeInTheDocument();
    expect(within(table).queryByText("demo")).toBeNull();
    expect(within(table).getAllByText("measured").length).toBeGreaterThan(0);
  });

  it("badges everything demo in demo mode", () => {
    view(base("context_sweep", false), { demo: true });
    const table = screen.getByRole("table", { name: "Points" });
    expect(within(table).queryByText("measured")).toBeNull();
    expect(within(table).queryByText("derived")).toBeNull();
    expect(within(table).getAllByText("demo").length).toBeGreaterThan(0);
  });

  it("shows insufficient samples for p99 at n = 20 and a value at n = 100", async () => {
    const { unmount } = view(sweep());
    const stats = screen.getByRole("table", { name: "Statistics by point" });
    expect(within(stats).getAllByText("insufficient samples (needs 100)").length).toBe(5);
    unmount();
    view(repeat());
    const stats2 = screen.getByRole("table", { name: "Statistics by point" });
    expect(within(stats2).queryByText(/insufficient samples/)).toBeNull();
  });

  it("changes the statistics when the metric changes", async () => {
    const user = userEvent.setup();
    view(sweep());
    const before = screen.getByRole("table", { name: "Statistics by point" }).textContent;
    await user.selectOptions(screen.getByLabelText("Metric"), "total_ms");
    expect(screen.getByRole("table", { name: "Statistics by point" }).textContent).not.toBe(before);
  });

  it("shows the context table for sweeps and a sentence when a line chart is impossible", () => {
    view(sweep());
    expect(screen.getByRole("table", { name: "Latency by prompt length" })).toBeInTheDocument();
    expect(screen.queryByText("A line chart needs at least two points.")).toBeNull();
  });

  it("falls back to the table and a sentence for a one-point sweep", () => {
    const r = sweep();
    view({ ...r, points: [r.points[0]!] });
    expect(screen.getByText("A line chart needs at least two points.")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Latency by prompt length" })).toBeInTheDocument();
  });

  it("renders a run with no points without error", () => {
    view({ ...sweep(), points: [] });
    expect(screen.getByText("No points were recorded.")).toBeInTheDocument();
  });

  it("never claims significance and says what the charts are", () => {
    view(sweep());
    expect(screen.getAllByText(/not a statistical significance test/i).length).toBeGreaterThan(0);
  });

  it("shows resources per point and 'not captured' for null", () => {
    const r = sweep();
    r.points[1] = { ...r.points[1]!, benchmark: { ...r.points[1]!.benchmark, resources: null } };
    view(r);
    expect(screen.getAllByText(/Resources during the measured runs/).length).toBe(5);
    expect(screen.getAllByText(/Not captured by this protocol version/).length).toBe(1);
  });

  it("downloads reports through the port with the right format", async () => {
    const user = userEvent.setup();
    const { props } = view(sweep());
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    await user.click(screen.getByRole("button", { name: "Download Markdown report" }));
    await user.click(screen.getByRole("button", { name: "Download HTML report" }));
    expect(props.getReport).toHaveBeenNthCalledWith(1, "md");
    expect(props.getReport).toHaveBeenNthCalledWith(2, "html");
    expect(screen.getByText(/state their methodology first/)).toBeInTheDocument();
  });

  it("disables reports and delete in demo mode with the reason", () => {
    view(base("context_sweep", false), { demo: true, canDelete: false, deleteReason: "Experiments cannot be deleted in demo mode." });
    expect(screen.getByRole("button", { name: "Download Markdown report" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download HTML report" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Delete experiment" })).toBeDisabled();
    expect(screen.getByText("Experiments cannot be deleted in demo mode.")).toBeInTheDocument();
  });

  it("calls onDelete from the Delete button", async () => {
    const user = userEvent.setup();
    const { props } = view(sweep());
    await user.click(screen.getByRole("button", { name: "Delete experiment" }));
    expect(props.onDelete).toHaveBeenCalledTimes(1);
  });

  it("renders hostile strings inert and keeps long names wrappable", () => {
    const r = sweep();
    const long = "x".repeat(300);
    r.experiment = { ...r.experiment, name: long, question: `${evil}\nsecond line | pipe` };
    r.warnings = [evil];
    const { container } = view(r);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getAllByText(evil).length).toBeGreaterThan(0);
    expect(screen.getByText(long).className).toMatch(/break-all|break-words/);
  });

  it.each([
    ["completed sweep", () => sweep()],
    ["completed repeat", () => repeat()],
    ["failed", () => ({ ...sweep(), run: { ...sweep().run, status: "failed" as const, errorCode: "inference_failed" } })],
    ["no points", () => ({ ...sweep(), points: [] })],
    ["demo", () => base("context_sweep", false)],
  ])("has no axe violations (%s)", async (_name, make) => {
    const { container } = view(make(), { demo: _name === "demo" });
    expect(await axe(container)).toHaveNoViolations();
  });
});
