import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import type { RunDetail } from "../../domain/run";
import { makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";
import { doneEvent, makeStream, tokenEvent } from "../../test/stream-helpers";

const evil = "<img src=x onerror=alert(1)>";
const metric = (v: number | null) => ({ value: v, provenance: "measured" as const });

function detail(id: string, over: Partial<RunDetail> = {}): RunDetail {
  return {
    requestId: id,
    createdAt: new Date("2026-11-29T10:00:00Z"),
    kind: "stream",
    status: "completed",
    finishReason: "length",
    promptTokens: 3,
    outputTokens: 3,
    ttft: metric(70),
    tpot: metric(26),
    decodeTps: metric(38),
    total: metric(130),
    environment: {},
    source: "live",
    tokenOffsetsNs: [70_000_000, 95_000_000, 122_000_000],
    config: {},
    ...over,
  };
}
const runsApi = (runs: RunDetail[], extra = {}) =>
  makeApi({
    listRuns: vi.fn(() => Promise.resolve({ items: runs, total: runs.length })),
    getRun: vi.fn((id: string) => {
      const found = runs.find((r) => r.requestId === id);
      return found ? Promise.resolve(found) : Promise.reject(new ApiError("run_not_found", "run not found", 404));
    }),
    ...extra,
  });
const tokenizeApi = (tokens: { id: number; text: string }[]) => ({ tokenize: vi.fn(() => Promise.resolve({ tokenCount: tokens.length, tokens })) });
const tokenizeText = async (user: ReturnType<typeof userEvent.setup>, text: string) => {
  await user.type(await screen.findByRole("textbox", { name: /text to tokenize/i }), text);
  await user.click(screen.getByRole("button", { name: "Tokenize" }));
};

describe("Visualizer tokenization", () => {
  it("renders chips with ids and visible whitespace", async () => {
    const user = userEvent.setup();
    renderApp(runsApi([], tokenizeApi([{ id: 5, text: "Hi" }, { id: 6, text: " there" }, { id: 7, text: "\n" }])), "/visualizer");
    await tokenizeText(user, "Hi there");
    const list = await screen.findByRole("list", { name: "Tokens" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[1]).toHaveTextContent("·there");
    expect(items[1]).toHaveTextContent("6");
    expect(items[2]).toHaveTextContent("↵");
    expect(screen.getByText(/3 tokens \(measured by the model tokenizer\)/)).toBeInTheDocument();
  });
  it("renders hostile token text as text", async () => {
    const user = userEvent.setup();
    const { container } = renderApp(runsApi([], tokenizeApi([{ id: 1, text: evil }])), "/visualizer");
    await tokenizeText(user, "x");
    await screen.findByRole("list", { name: "Tokens" });
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("list", { name: "Tokens" })).toHaveTextContent("<img·src=x·onerror=alert(1)>");
  });
  it("disables Tokenize for an empty prompt and handles a 4000-character prompt", async () => {
    const user = userEvent.setup();
    const api = runsApi([], tokenizeApi([{ id: 1, text: "x" }]));
    renderApp(api, "/visualizer");
    expect(await screen.findByRole("button", { name: "Tokenize" })).toBeDisabled();
    const box = screen.getByRole("textbox", { name: /text to tokenize/i });
    await user.click(box);
    await user.paste("x".repeat(4000));
    expect(screen.getByRole("button", { name: "Tokenize" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Tokenize" }));
    await screen.findByRole("list", { name: "Tokens" });
    await user.type(box, "y");
    expect(screen.getByRole("button", { name: "Tokenize" })).toBeDisabled();
    expect(screen.getByText(/at most 4000 characters/)).toBeInTheDocument();
  });
  it("shows an error alert on failure, never demo content", async () => {
    const user = userEvent.setup();
    const tokenize = vi.fn(() => Promise.reject(new ApiError("model_not_loaded", "model is not loaded", 409, "rid-5")));
    renderApp(runsApi([], { tokenize }), "/visualizer");
    await tokenizeText(user, "hello");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("model is not loaded");
    expect(alert).toHaveTextContent("Request ID: rid-5");
    expect(screen.queryByRole("list", { name: "Tokens" })).not.toBeInTheDocument();
  });
});

describe("Visualizer run timeline", () => {
  it("defaults to the newest run, shows the table alternative and the boundary notes", async () => {
    const api = runsApi([detail("run-new"), detail("run-old")]);
    renderApp(api, "/visualizer");
    expect(await screen.findByRole("table", { name: /per-token timing/i })).toBeInTheDocument();
    expect(api.getRun).toHaveBeenCalledWith("run-new");
    expect(screen.getByText(/TTFT covers tokenization, prefill and first-token selection/)).toBeInTheDocument();
    expect(screen.getByText(/Transformers exposes no separate prefill timer/)).toBeInTheDocument();
    expect(screen.getByText(/includes tokenization and excludes queue wait/)).toBeInTheDocument();
    const rows = within(screen.getByRole("table", { name: /per-token timing/i })).getAllByRole("row");
    expect(rows).toHaveLength(4);
    expect(screen.getAllByText("measured").length).toBeGreaterThan(0);
  });
  it("lets the user pick another run", async () => {
    const user = userEvent.setup();
    const api = runsApi([detail("run-new"), detail("run-old")]);
    renderApp(api, "/visualizer");
    await screen.findByRole("table", { name: /per-token timing/i });
    await user.selectOptions(screen.getByRole("combobox", { name: "Run" }), "run-old");
    await waitFor(() => expect(api.getRun).toHaveBeenCalledWith("run-old"));
  });
  it("uses the run just generated in the Playground and shows its KV estimate as derived", async () => {
    const s = makeStream();
    const user = userEvent.setup();
    const api = runsApi([detail("run-other"), detail("run-live-1")], { streamGenerate: s.gen });
    renderApp(api, "/playground");
    await user.type(await screen.findByRole("textbox", { name: /prompt/i }), "hello");
    await user.click(screen.getByRole("button", { name: "Generate" }));
    act(() => s.push(tokenEvent(0, "a"), doneEvent()));
    await screen.findByText("Generation finished");
    await user.click(screen.getByRole("link", { name: "Visualizer" }));
    await waitFor(() => expect(api.getRun).toHaveBeenCalledWith("run-live-1"));
    const kv = await screen.findByRole("region", { name: /KV cache/i });
    expect(within(kv).getByText("derived")).toBeInTheDocument();
    expect(kv).toHaveTextContent(/estimated from model config, not measured/);
  });
  it("says the KV estimate is not stored for past runs", async () => {
    renderApp(runsApi([detail("run-new")]), "/visualizer");
    expect(await screen.findByText(/Not stored for past runs/)).toBeInTheDocument();
  });
  it("shows an empty state for a failed run or a run without offsets", async () => {
    renderApp(runsApi([detail("run-failed", { status: "failed", tokenOffsetsNs: [], outputTokens: null })]), "/visualizer");
    expect(await screen.findByText(/no per-token timing/i)).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: /per-token timing/i })).not.toBeInTheDocument();
  });
  it("shows n/a decode stats for a one-token run", async () => {
    renderApp(runsApi([detail("run-1tok", { tokenOffsetsNs: [70_000_000], outputTokens: 1 })]), "/visualizer");
    expect(await screen.findByText(/Mean decode interval: n\/a/)).toBeInTheDocument();
  });
  it("shows a message when there are no runs at all", async () => {
    renderApp(runsApi([]), "/visualizer");
    expect(await screen.findByText(/No runs yet/)).toBeInTheDocument();
  });
  it("shows an error alert when a run cannot be loaded and corrupt offsets are reported", async () => {
    renderApp(runsApi([detail("bad", { tokenOffsetsNs: [5, 4] })]), "/visualizer");
    expect(await screen.findByRole("alert")).toHaveTextContent(/timing data is invalid/i);
  });
});

describe("Visualizer diagram, demo mode and accessibility", () => {
  it("labels the phase diagram illustrative and shows no numbers in it", async () => {
    renderApp(runsApi([]), "/visualizer");
    const figure = await screen.findByRole("img", { name: /prefill.*decode/i });
    expect(screen.getByText("Illustrative, not measured")).toBeInTheDocument();
    expect(figure.textContent ?? "").not.toMatch(/\d/);
  });
  it("demo mode shows the banner, demo badges and no measured badge", async () => {
    renderApp(new DemoInferxApi(), "/visualizer");
    expect(await screen.findByText(/Demo mode — sample data, not measurements/)).toBeInTheDocument();
    await screen.findByRole("table", { name: /per-token timing/i });
    expect(screen.getAllByText("demo").length).toBeGreaterThan(2);
    expect(screen.queryByText("measured")).not.toBeInTheDocument();
  });
  it("has no axe violations and is keyboard reachable", async () => {
    const user = userEvent.setup();
    const { container } = renderApp(runsApi([detail("run-new")], tokenizeApi([{ id: 1, text: "a" }])), "/visualizer");
    await screen.findByRole("table", { name: /per-token timing/i });
    await tokenizeText(user, "a");
    await screen.findByRole("list", { name: "Tokens" });
    expect(await axe(container)).toHaveNoViolations();
    await user.tab();
    expect(document.activeElement).not.toBe(document.body);
  });
});
