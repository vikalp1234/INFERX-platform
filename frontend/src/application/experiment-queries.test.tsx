import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../domain/api-error";
import type { ExperimentRun } from "../domain/experiment";
import { makeApi } from "../test/fake-api";
import { ApiProvider } from "./api-context";
import { useCreateExperiment, useDeleteExperiment, useExperimentResults, useExperimentRun } from "./experiment-queries";

const PROMPT_MARKER = "PROMPT-TEXT-MARKER-QQ";
const run = (over: Partial<ExperimentRun> = {}): ExperimentRun => ({
  runId: "run-1",
  experimentId: "exp-1",
  createdAt: new Date(),
  finishedAt: null,
  status: "running",
  errorCode: null,
  pointsPlanned: 3,
  pointsDone: 1,
  ...over,
});

function setup(api = makeApi()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>{children}</ApiProvider>
    </QueryClientProvider>
  );
  return { client, wrapper, api };
}

describe("useExperimentRun", () => {
  it("start is single-flight and passes the prompt to the port only", async () => {
    const state = { run: run() };
    const api = makeApi({
      startExperimentRun: vi.fn(() => Promise.resolve(state.run)),
      getExperimentRun: vi.fn(() => Promise.resolve(state.run)),
    });
    const { wrapper, client } = setup(api);
    const { result } = renderHook(() => useExperimentRun(), { wrapper });
    act(() => {
      result.current.start("exp-1", PROMPT_MARKER);
      result.current.start("exp-1", PROMPT_MARKER);
    });
    await waitFor(() => expect(result.current.isActive).toBe(true));
    expect(api.startExperimentRun).toHaveBeenCalledTimes(1);
    expect(api.startExperimentRun).toHaveBeenCalledWith("exp-1", PROMPT_MARKER);
    expect(JSON.stringify(client.getQueryCache().getAll().map((q) => q.queryKey))).not.toContain(PROMPT_MARKER);
    expect(result.current.run?.pointsDone).toBe(1);
  });

  it("polls while running, stops at a terminal status and calls onFinished once", async () => {
    const state = { run: run() };
    const api = makeApi({
      startExperimentRun: vi.fn(() => Promise.resolve(state.run)),
      getExperimentRun: vi.fn(() => Promise.resolve(state.run)),
    });
    const onFinished = vi.fn();
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useExperimentRun(onFinished), { wrapper });
    act(() => result.current.start("exp-1", null));
    await waitFor(() => expect(result.current.isActive).toBe(true));
    state.run = run({ status: "completed", pointsDone: 3, finishedAt: new Date() });
    await waitFor(() => expect(result.current.isActive).toBe(false), { timeout: 3000 });
    expect(onFinished).toHaveBeenCalledTimes(1);
    expect(onFinished.mock.calls[0]?.[0]).toMatchObject({ status: "completed" });
    const calls = vi.mocked(api.getExperimentRun).mock.calls.length;
    await new Promise((r) => setTimeout(r, 1300));
    expect(vi.mocked(api.getExperimentRun).mock.calls.length).toBe(calls);
    expect(onFinished).toHaveBeenCalledTimes(1);
  });

  it("cancel calls the port once on a double click", async () => {
    const api = makeApi({
      startExperimentRun: vi.fn(() => Promise.resolve(run())),
      getExperimentRun: vi.fn(() => Promise.resolve(run())),
      cancelExperimentRun: vi.fn(() => Promise.resolve(run({ status: "cancelled" }))),
    });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useExperimentRun(), { wrapper });
    act(() => result.current.start("exp-1", null));
    await waitFor(() => expect(result.current.isActive).toBe(true));
    act(() => {
      result.current.cancel();
      result.current.cancel();
    });
    await waitFor(() => expect(result.current.run?.status).toBe("cancelled"));
    expect(api.cancelExperimentRun).toHaveBeenCalledTimes(1);
  });

  it("re-adopts an active run on mount without starting a new one", async () => {
    const api = makeApi({
      listActiveExperimentRuns: vi.fn(() => Promise.resolve([run({ pointsDone: 2 })])),
      getExperimentRun: vi.fn(() => Promise.resolve(run({ pointsDone: 2 }))),
    });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useExperimentRun(), { wrapper });
    await waitFor(() => expect(result.current.run?.pointsDone).toBe(2));
    expect(result.current.isActive).toBe(true);
    expect(api.startExperimentRun).not.toHaveBeenCalled();
  });

  it("treats a 404 on poll as gone and allows a new start", async () => {
    const state = { gone: false };
    const api = makeApi({
      startExperimentRun: vi.fn(() => Promise.resolve(run())),
      getExperimentRun: vi.fn(() => (state.gone ? Promise.reject(new ApiError("experiment_run_not_found", "x", 404)) : Promise.resolve(run()))),
    });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useExperimentRun(), { wrapper });
    act(() => result.current.start("exp-1", null));
    await waitFor(() => expect(result.current.isActive).toBe(true));
    state.gone = true;
    await waitFor(() => expect(result.current.isGone).toBe(true), { timeout: 3000 });
    expect(result.current.isActive).toBe(false);
    act(() => result.current.start("exp-1", null));
    await waitFor(() => expect(api.startExperimentRun).toHaveBeenCalledTimes(2));
  });

  it("surfaces a rejected start without keeping the prompt anywhere", async () => {
    const err = new ApiError("prompt_hash_mismatch", "mismatch", 422, "rid-1");
    const api = makeApi({ startExperimentRun: vi.fn(() => Promise.reject(err)) });
    const { wrapper, client } = setup(api);
    const { result } = renderHook(() => useExperimentRun(), { wrapper });
    act(() => result.current.start("exp-1", PROMPT_MARKER));
    await waitFor(() => expect(result.current.error).toBe(err));
    expect(result.current.isActive).toBe(false);
    expect(JSON.stringify(client.getQueryCache().getAll().map((q) => q.queryKey))).not.toContain(PROMPT_MARKER);
    expect(String((result.current.error as Error).message)).not.toContain(PROMPT_MARKER);
    act(() => result.current.start("exp-1", PROMPT_MARKER));
    await waitFor(() => expect(api.startExperimentRun).toHaveBeenCalledTimes(2));
  });
});

describe("results and mutations", () => {
  it("keys the results query by api mode and run", async () => {
    const results = { experiment: {}, run: {}, points: [], warnings: [], percentileMethod: "" };
    const api = makeApi({ getExperimentResults: vi.fn(() => Promise.resolve(results as never)) });
    const { wrapper, client } = setup(api);
    const { result } = renderHook(() => useExperimentResults("exp-1", "run-9"), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.getExperimentResults).toHaveBeenCalledWith("exp-1", "run-9");
    expect(client.getQueryCache().getAll()[0]?.queryKey).toEqual(["experiment-results", "live", "exp-1", "run-9"]);
    const idle = renderHook(() => useExperimentResults(null, null), { wrapper });
    expect(idle.result.current.fetchStatus).toBe("idle");
  });

  it("create and delete invalidate the experiment list", async () => {
    const api = makeApi({ createExperiment: vi.fn(() => Promise.resolve({} as never)), deleteExperiment: vi.fn(() => Promise.resolve()) });
    const { wrapper, client } = setup(api);
    const spy = vi.spyOn(client, "invalidateQueries");
    const create = renderHook(() => useCreateExperiment(), { wrapper });
    await act(() => create.result.current.mutateAsync({} as never));
    const del = renderHook(() => useDeleteExperiment(), { wrapper });
    await act(() => del.result.current.mutateAsync("exp-1"));
    const keys = spy.mock.calls.map((c) => JSON.stringify((c[0] as { queryKey: unknown }).queryKey));
    expect(keys.filter((k) => k.includes("experiments")).length).toBeGreaterThanOrEqual(2);
    expect(keys.some((k) => k.includes("experiment-results"))).toBe(true);
  });
});
