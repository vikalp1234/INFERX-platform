import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ExperimentForm } from "./ExperimentForm";

describe("ExperimentForm", () => {
  it("sends measured and warm-up runs as numbers and max new tokens only when set", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<ExperimentForm disabledReason={null} onSubmit={onSubmit} />);
    await user.type(screen.getByLabelText("Name"), "n1");
    await user.type(screen.getByLabelText("Question"), "Q");
    await user.type(screen.getByLabelText("Prompt"), "hello");
    await user.clear(screen.getByLabelText("Measured runs"));
    await user.type(screen.getByLabelText("Measured runs"), "100");
    await user.type(screen.getByLabelText("Max new tokens (optional)"), "8");
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    expect(onSubmit).toHaveBeenCalledWith({ name: "n1", question: "Q", kind: "repeat", prompt: "hello", sweepTargets: null, warmupRuns: 1, measuredRuns: 100, maxNewTokens: 8 });
  });

  it("rejects a hostile name, an empty target set and out-of-range runs", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<ExperimentForm disabledReason={null} onSubmit={onSubmit} />);
    await user.click(screen.getByRole("radio", { name: "Context-length sweep" }));
    await user.type(screen.getByLabelText("Name"), "=cmd");
    await user.type(screen.getByLabelText("Question"), "Q");
    for (const t of [16, 64, 128, 256]) await user.click(screen.getByRole("checkbox", { name: `${t} tokens` }));
    await user.clear(screen.getByLabelText("Measured runs"));
    await user.type(screen.getByLabelText("Measured runs"), "0");
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(/Name must start/);
    expect(alert).toHaveTextContent(/Choose 1 to 7/);
    expect(alert).toHaveTextContent(/measured runs/);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("does nothing when disabled and says why", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<ExperimentForm disabledReason="Not in demo mode." onSubmit={onSubmit} />);
    expect(screen.getByText("Not in demo mode.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create experiment" }));
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
