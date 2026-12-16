import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeApi } from "../test/fake-api";
import { ApiProvider } from "./api-context";
import { useFailureEvents, useObservabilitySummary } from "./observability-queries";

const wrap = (api: ReturnType<typeof makeApi>) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>{children}</ApiProvider>
    </QueryClientProvider>
  );
};

const setVisibility = (state: "visible" | "hidden") => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });

describe("observability queries", () => {
  beforeEach(() => setVisibility("visible"));
  afterEach(() => {
    vi.useRealTimers();
    setVisibility("visible");
  });

  it("loads the summary and the events once when auto-refresh is off", async () => {
    const api = makeApi();
    const { result } = renderHook(() => ({ s: useObservabilitySummary(false), e: useFailureEvents(25, false) }), { wrapper: wrap(api) });
    await waitFor(() => expect(result.current.s.isSuccess && result.current.e.isSuccess).toBe(true));
    expect(api.listFailureEvents).toHaveBeenCalledWith(25);
    await new Promise((r) => setTimeout(r, 120));
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(1);
  });

  it("polls every 5 s while auto-refresh is on and the tab is visible", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = makeApi();
    const { result } = renderHook(() => useObservabilitySummary(true), { wrapper: wrap(api) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(5100);
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(5100);
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(3);
  });

  it("does not poll while the tab is hidden", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setVisibility("hidden");
    const api = makeApi();
    const { result } = renderHook(() => useFailureEvents(10, true), { wrapper: wrap(api) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    await vi.advanceTimersByTimeAsync(16000);
    expect(api.listFailureEvents).toHaveBeenCalledTimes(1);
  });

  it("surfaces an error without retrying", async () => {
    const api = makeApi({ getObservabilitySummary: vi.fn(() => Promise.reject(new Error("down"))) });
    const { result } = renderHook(() => useObservabilitySummary(false), { wrapper: wrap(api) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(api.getObservabilitySummary).toHaveBeenCalledTimes(1);
  });
});
