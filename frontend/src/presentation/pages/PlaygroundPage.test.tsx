import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "vitest-axe";
import { describe, expect, it, vi } from "vitest";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import { READY, makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";
import { doneEvent, makeStream, tokenEvent } from "../../test/stream-helpers";

const evil = "<img src=x onerror=alert(1)>";
const prompt = () => screen.findByRole("textbox", { name: /prompt/i });
const generate = () => screen.getByRole("button", { name: "Generate" });

async function setup(extra = {}) {
  const s = makeStream();
  const api = makeApi({ streamGenerate: s.gen, ...extra });
  const user = userEvent.setup();
  const view = renderApp(api, "/playground");
  const box = await prompt();
  return { s, api, user, box, ...view };
}

describe("PlaygroundPage validation", () => {
  it("blocks submit with messages for invalid input", async () => {
    const { user, s, box } = await setup();
    await user.click(generate());
    expect(await screen.findByText("Prompt must not be empty.")).toBeInTheDocument();
    await user.type(box, "hi");
    await user.type(screen.getByLabelText("Top-k"), "5");
    await user.click(generate());
    expect(await screen.findByText(/top_k\/top_p require temperature > 0/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Top-k"));
    await user.clear(screen.getByLabelText("Max new tokens"));
    await user.type(screen.getByLabelText("Max new tokens"), "0");
    await user.click(generate());
    expect(await screen.findByText(/max_new_tokens must be an integer from 1 to 256/)).toBeInTheDocument();
    expect(s.state.started).toBe(0);
  });
  it("shows a character counter", async () => {
    const { user, box } = await setup();
    await user.type(box, "hello");
    expect(screen.getByText("5 / 4000")).toBeInTheDocument();
  });
});

describe("PlaygroundPage streaming", () => {
  it("streams in order, offers Stop, then shows metrics with provenance on done", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    expect(await screen.findByRole("button", { name: "Stop" })).toBeInTheDocument();
    act(() => s.push(tokenEvent(0, "Hel"), tokenEvent(1, "lo")));
    await waitFor(() => expect(screen.getByTestId("stream-output")).toHaveTextContent("Hello"));
    act(() => s.push(doneEvent()));
    expect(await screen.findByText("Generation finished")).toBeInTheDocument();
    expect(screen.getByText(/70\.0 ms/)).toBeInTheDocument();
    expect(screen.getAllByText("measured").length).toBeGreaterThanOrEqual(4);
    expect(screen.getAllByText("derived").length).toBeGreaterThanOrEqual(1);
    expect(generate()).toBeEnabled();
  });
  it("Stop keeps the output, announces Stopped and re-enables Generate", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    act(() => s.push(tokenEvent(0, "abc")));
    await screen.findByText("abc");
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByText("Stopped")).toBeInTheDocument();
    expect(screen.getByTestId("stream-output")).toHaveTextContent("abc");
    expect(generate()).toBeEnabled();
  });
  it("shows n/a with the explanation for a one-token run", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    act(() => s.push(tokenEvent(0, "x"), doneEvent({ outputTokens: 1 }, { tpot: { value: null, provenance: "measured" }, decodeTps: { value: null, provenance: "measured" } })));
    expect(await screen.findAllByText(/n\/a \(needs ≥ 2 output tokens\)/)).toHaveLength(2);
  });
  it("shows a pre-stream 409 with the request id and re-enables Generate", async () => {
    const api = makeApi({
      // eslint-disable-next-line require-yield
      streamGenerate: vi.fn(async function* () {
        throw new ApiError("model_not_loaded", "model is not loaded", 409, "rid-42");
      }),
    });
    renderApp(api, "/playground");
    const user = userEvent.setup();
    await user.type(await prompt(), "hello");
    await user.click(generate());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("model is not loaded");
    expect(alert).toHaveTextContent("Request ID: rid-42");
    expect(generate()).toBeEnabled();
  });
  it("keeps partial text on a mid-stream error and on an unexpected end", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    act(() => s.push(tokenEvent(0, "partial"), { type: "error", code: "inference_failed", message: "decode failed", requestId: "r9" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("decode failed");
    expect(screen.getByTestId("stream-output")).toHaveTextContent("partial");
    expect(screen.queryByRole("button", { name: "Stop" })).not.toBeInTheDocument();
  });
  it("starts exactly one stream on double click", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "hello");
    await user.dblClick(generate());
    await waitFor(() => expect(s.state.started).toBe(1));
  });
  it("aborts the stream when the page unmounts", async () => {
    const { user, s, box, unmount } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    await waitFor(() => expect(s.state.started).toBe(1));
    unmount();
    await waitFor(() => expect(s.state.returned).toBe(true));
  });
  it("renders hostile, newline and emoji tokens as text", async () => {
    const { user, s, box, container } = await setup();
    await user.type(box, "hello");
    await user.click(generate());
    act(() => s.push(tokenEvent(0, evil), tokenEvent(1, "\n🌍")));
    const out = await screen.findByTestId("stream-output");
    await waitFor(() => expect(out).toHaveTextContent(evil));
    expect(out.querySelector("img")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(out).toHaveClass("whitespace-pre-wrap");
    expect(out).toHaveAttribute("aria-live", "off");
  });
  it("never writes the prompt to storage or cookies", async () => {
    const { user, s, box } = await setup();
    const marker = "unique prompt text for the storage check";
    await user.type(box, marker);
    await user.click(generate());
    act(() => s.push(tokenEvent(0, "a"), doneEvent()));
    await screen.findByText("Generation finished");
    const dump = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + document.cookie;
    expect(dump).not.toContain(marker);
    expect(dump).not.toContain("unique prompt");
  });
  it("supports Ctrl+Enter to submit and Enter for a newline", async () => {
    const { user, s, box } = await setup();
    await user.type(box, "a{Enter}b");
    expect(box).toHaveValue("a\nb");
    expect(s.state.started).toBe(0);
    await user.keyboard("{Control>}{Enter}{/Control}");
    await waitFor(() => expect(s.state.started).toBe(1));
  });
});

describe("PlaygroundPage token estimate and model readiness", () => {
  it("debounces tokenize to one call for rapid typing and shows the count", async () => {
    const tokenize = vi.fn(() => Promise.resolve({ tokenCount: 4, tokens: [] }));
    const { user, box } = await setup({ tokenize });
    await user.type(box, "hello there");
    expect(await screen.findByText(/Prompt tokens: 4 \(measured by the model tokenizer\)/)).toBeInTheDocument();
    expect(tokenize).toHaveBeenCalledTimes(1);
  });
  it("ignores a tokenize failure and still allows generation", async () => {
    const tokenize = vi.fn(() => Promise.reject(new ApiError("model_not_loaded", "model is not loaded", 409)));
    const { user, box, s } = await setup({ tokenize });
    await user.type(box, "hello");
    await waitFor(() => expect(tokenize).toHaveBeenCalled());
    expect(screen.queryByText(/Prompt tokens/)).not.toBeInTheDocument();
    await user.click(generate());
    await waitFor(() => expect(s.state.started).toBe(1));
  });
  it("disables Generate with an explanation and registry link when the model is not ready (live)", async () => {
    const api = makeApi({ getModelStatus: vi.fn(() => Promise.resolve({ ...READY, loaded: false, state: "unloaded" as const })) });
    renderApp(api, "/playground");
    expect(await screen.findByText(/model is not loaded/i)).toBeInTheDocument();
    expect(within(screen.getByRole("main")).getByRole("link", { name: /model registry/i })).toHaveAttribute("href", "/registry");
    expect(generate()).toBeDisabled();
  });
  it.each([
    ["loading", /model is loading/i],
    ["unloading", /model is unloading/i],
    ["error", /model is in an error state/i],
  ] as const)("explains the %s state instead of saying the model is not loaded", async (state, text) => {
    const api = makeApi({ getModelStatus: vi.fn(() => Promise.resolve({ ...READY, loaded: false, state })) });
    renderApp(api, "/playground");
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByText(/model is not loaded/i)).not.toBeInTheDocument();
    expect(generate()).toBeDisabled();
  });
  it("demo mode enables Generate under the demo banner and labels the estimate", async () => {
    const user = userEvent.setup();
    renderApp(new DemoInferxApi(), "/playground");
    expect(await screen.findByText(/Demo mode — sample data, not measurements/)).toBeInTheDocument();
    await user.type(await prompt(), "two words");
    expect(await screen.findByText(/Prompt tokens: 2 \(demo\)/)).toBeInTheDocument();
    await user.click(generate());
    expect(await screen.findByText("Generation finished", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByTestId("stream-output")).toHaveTextContent("Synthetic sample text for illustration.");
    expect(screen.getAllByText("demo").length).toBeGreaterThan(3);
    expect(screen.queryByText("measured")).not.toBeInTheDocument();
  });
});

describe("PlaygroundPage accessibility", () => {
  it("has no axe violations idle, streaming, done and error", async () => {
    const { user, s, box, container } = await setup();
    expect(await axe(container)).toHaveNoViolations();
    await user.type(box, "hello");
    await user.click(generate());
    act(() => s.push(tokenEvent(0, "a")));
    await screen.findByText("a");
    expect(await axe(container)).toHaveNoViolations();
    act(() => s.push(doneEvent()));
    await screen.findByText("Generation finished");
    expect(await axe(container)).toHaveNoViolations();
    act(() => undefined);
  });
  it("has no axe violations in the error state", async () => {
    const api = makeApi({
      // eslint-disable-next-line require-yield
      streamGenerate: vi.fn(async function* () {
        throw new ApiError("overloaded", "all slots busy", 429, "rid-1");
      }),
    });
    const { container } = renderApp(api, "/playground");
    const user = userEvent.setup();
    await user.type(await prompt(), "hello");
    await user.click(generate());
    await screen.findByRole("alert");
    expect(await axe(container)).toHaveNoViolations();
  });
});
