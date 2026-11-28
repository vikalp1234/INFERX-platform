import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { testQueryClient } from "../test/render-app";
import { makeApi } from "../test/fake-api";
import { ApiProvider } from "./api-context";
import { useModelStatus } from "./queries";

function Probe() {
  useModelStatus();
  return null;
}

function mount(api = makeApi()) {
  const view = render(
    <ApiProvider api={api}>
      <QueryClientProvider client={testQueryClient()}>
        <Probe />
      </QueryClientProvider>
    </ApiProvider>,
  );
  return { api, ...view };
}

function setHidden(hidden: boolean) {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (hidden ? "hidden" : "visible") });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("useModelStatus polling", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    setHidden(false);
    vi.useRealTimers();
  });

  it("polls every 2 seconds while mounted and visible", async () => {
    const { api } = mount();
    await vi.advanceTimersByTimeAsync(0);
    const first = vi.mocked(api.getModelStatus).mock.calls.length;
    await vi.advanceTimersByTimeAsync(6100);
    expect(vi.mocked(api.getModelStatus).mock.calls.length).toBeGreaterThanOrEqual(first + 3);
  });

  it("stops polling after unmount", async () => {
    const { api, unmount } = mount();
    await vi.advanceTimersByTimeAsync(2100);
    unmount();
    const after = vi.mocked(api.getModelStatus).mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(vi.mocked(api.getModelStatus).mock.calls.length).toBe(after);
  });

  it("does not poll while the tab is hidden", async () => {
    const { api } = mount();
    await vi.advanceTimersByTimeAsync(0);
    setHidden(true);
    const before = vi.mocked(api.getModelStatus).mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(vi.mocked(api.getModelStatus).mock.calls.length).toBe(before);
  });
});
