import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { axe } from "vitest-axe";
import { describe, expect, it } from "vitest";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { ApiError } from "../../domain/api-error";
import { APPROVED_MODEL } from "../../domain/model-catalog";
import type { ModelStatus } from "../../domain/model";
import { READY, makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";

const approved: ModelStatus = { ...READY, modelId: APPROVED_MODEL.id, revision: APPROVED_MODEL.revision };
const withState = (state: ModelStatus["state"], extra: Partial<ModelStatus> = {}): ModelStatus => ({
  ...approved,
  state,
  loaded: state === "ready" || state === "busy",
  ...extra,
});
const statusApi = (status: ModelStatus, extra = {}) => makeApi({ getModelStatus: vi.fn(() => Promise.resolve(status)), ...extra });
const load = () => screen.findByRole("button", { name: "Load model" });
const unload = () => screen.findByRole("button", { name: "Unload model" });

describe("catalog", () => {
  it("shows the approved model entry with its pinned revision and licence note", async () => {
    renderApp(statusApi(withState("ready")), "/registry");
    expect(await screen.findByText(APPROVED_MODEL.id)).toBeInTheDocument();
    expect(screen.getByText(APPROVED_MODEL.revision, { selector: "code" })).toBeInTheDocument();
    expect(screen.getByText(/Apache-2.0/)).toBeInTheDocument();
    expect(screen.getByText(/Model code and weights carry separate licenses/i)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /huggingface\.co/i });
    expect(link).toHaveAttribute("href", APPROVED_MODEL.sourceUrl);
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.getByText(/one model at a time/i)).toBeInTheDocument();
  });

  it("confirms a matching revision and warns on a different one", async () => {
    const { unmount } = renderApp(statusApi(withState("ready")), "/registry");
    expect(await screen.findByText("Running revision matches the approved pin")).toBeInTheDocument();
    unmount();
    renderApp(statusApi(withState("ready", { revision: "b".repeat(40) })), "/registry");
    expect(await screen.findByRole("alert")).toHaveTextContent(/does not match the approved pin/i);
  });

  it("has no accessibility violations", async () => {
    const { container } = renderApp(statusApi(withState("ready")), "/registry");
    await unload();
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("lifecycle controls availability", () => {
  it("disables both buttons with an explanation when control is disabled on the server", async () => {
    renderApp(statusApi(withState("ready", { controlEnabled: false })), "/registry");
    expect(await load()).toBeDisabled();
    expect(await unload()).toBeDisabled();
    expect(screen.getByText(/Model control is disabled on the server \(INFERX_MODEL_CONTROL_ENABLED=false\)/)).toBeInTheDocument();
  });

  it("ready: Unload enabled, Load disabled", async () => {
    renderApp(statusApi(withState("ready")), "/registry");
    expect(await unload()).toBeEnabled();
    expect(await load()).toBeDisabled();
  });

  it("unloaded: Load enabled, Unload disabled", async () => {
    renderApp(statusApi(withState("unloaded")), "/registry");
    expect(await load()).toBeEnabled();
    expect(await unload()).toBeDisabled();
  });

  it("error state enables Load", async () => {
    renderApp(statusApi(withState("error")), "/registry");
    expect(await load()).toBeEnabled();
  });

  it.each(["loading", "unloading", "busy", "unknown"] as const)("%s disables both buttons and says why", async (state) => {
    renderApp(statusApi(withState(state)), "/registry");
    expect(await load()).toBeDisabled();
    expect(await unload()).toBeDisabled();
    expect(screen.getByTestId("control-explanation")).toHaveTextContent(new RegExp(state === "unknown" ? "unknown" : state, "i"));
  });

  it("demo mode disables the controls with the demo explanation and sends no request", async () => {
    const demo = new DemoInferxApi();
    const spy = vi.spyOn(demo, "loadModel");
    renderApp(demo, "/registry");
    expect(await load()).toBeDisabled();
    expect(screen.getByTestId("control-explanation")).toHaveTextContent(/unavailable in demo mode/i);
    await userEvent.setup().click(await load());
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("lifecycle actions", () => {
  it("Load sends one request and refetches the status", async () => {
    const api = statusApi(withState("unloaded"));
    renderApp(api, "/registry");
    const user = userEvent.setup();
    await user.click(await load());
    expect(api.loadModel).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(vi.mocked(api.getModelStatus).mock.calls.length).toBeGreaterThanOrEqual(2));
  });

  it("Unload opens a dialog; Escape cancels without a request and returns focus", async () => {
    const api = statusApi(withState("ready"));
    renderApp(api, "/registry");
    const user = userEvent.setup();
    const button = await unload();
    await user.click(button);
    const dialog = screen.getByRole("dialog", { name: /unload the model/i });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.unloadModel).not.toHaveBeenCalled();
    expect(button).toHaveFocus();
  });

  it("confirming sends exactly one request even on double click, then refetches", async () => {
    let resolve!: (s: ModelStatus) => void;
    const api = statusApi(withState("ready"), { unloadModel: vi.fn(() => new Promise<ModelStatus>((r) => (resolve = r))) });
    renderApp(api, "/registry");
    const user = userEvent.setup();
    await user.click(await unload());
    const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Unload" });
    await user.dblClick(confirm);
    expect(api.unloadModel).toHaveBeenCalledTimes(1);
    resolve(withState("unloaded"));
    await waitFor(() => expect(vi.mocked(api.getModelStatus).mock.calls.length).toBeGreaterThanOrEqual(2));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a pending request disables the buttons and marks the group busy", async () => {
    const api = statusApi(withState("unloaded"), { loadModel: vi.fn(() => new Promise<ModelStatus>(() => undefined)) });
    renderApp(api, "/registry");
    await userEvent.setup().click(await load());
    expect(await load()).toBeDisabled();
    expect(screen.getByRole("group", { name: /model controls/i })).toHaveAttribute("aria-busy", "true");
  });

  it("shows a 409 model_busy message with its request id", async () => {
    const api = statusApi(withState("ready"), {
      unloadModel: vi.fn(() => Promise.reject(new ApiError("model_busy", "model is serving inference", 409, "rid-42"))),
    });
    renderApp(api, "/registry");
    const user = userEvent.setup();
    await user.click(await unload());
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Unload" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("model is serving inference");
    expect(alert).toHaveTextContent("Request ID: rid-42");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows a generic message for a non-API failure", async () => {
    const api = statusApi(withState("unloaded"), { loadModel: vi.fn(() => Promise.reject(new Error("boom"))) });
    renderApp(api, "/registry");
    await userEvent.setup().click(await load());
    expect(await screen.findByRole("alert")).toHaveTextContent(/failed/i);
  });

  it("the dialog is keyboard operable: focus stays inside and Enter confirms", async () => {
    const api = statusApi(withState("ready"));
    renderApp(api, "/registry");
    const user = userEvent.setup();
    await user.click(await unload());
    const dialog = screen.getByRole("dialog");
    const cancel = within(dialog).getByRole("button", { name: "Cancel" });
    const confirm = within(dialog).getByRole("button", { name: "Unload" });
    expect(cancel).toHaveFocus();
    await user.tab();
    expect(confirm).toHaveFocus();
    await user.tab();
    expect(cancel).toHaveFocus();
    await user.tab({ shift: true });
    expect(confirm).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(api.unloadModel).toHaveBeenCalledTimes(1));
  });
});
