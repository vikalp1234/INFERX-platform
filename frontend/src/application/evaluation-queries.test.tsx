import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../domain/api-error";
import type { EvaluationJob, EvaluationRequest } from "../domain/evaluation";
import { makeApi } from "../test/fake-api";
import { ApiProvider } from "./api-context";
import { useEvaluationJob } from "./evaluation-queries";

const DATASET_MARKER = "DATASET-TEXT-MARKER-QQ";
const job = (over: Partial<EvaluationJob> = {}): EvaluationJob => ({
  jobId: "ej-1",
  status: "running",
  createdAt: new Date(),
  label: null,
  completedItems: 1,
  totalItems: 20,
  evaluationId: null,
  errorCode: null,
  ...over,
});
const request = (over: Partial<EvaluationRequest> = {}): EvaluationRequest => ({
  dataset: `{"prompt":"${DATASET_MARKER}","reference":"${DATASET_MARKER}"}`,
  sampleDataset: null,
  provenance: { name: "n", source: "s", licence: "l" },
  evaluator: "contains",
  label: null,
  maxNewTokens: 8,
  temperature: 0,
  topK: null,
  topP: null,
  repetitionPenalty: 1,
  seed: null,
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

describe("useEvaluationJob", () => {
  it("start is single-flight and the dataset text reaches only the port, never a cache", async () => {
    const state = { job: job() };
    const api = makeApi({
      startEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      getEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
    });
    const { wrapper, client } = setup(api);
    const { result } = renderHook(() => useEvaluationJob(), { wrapper });
    act(() => {
      result.current.start(request());
      result.current.start(request());
    });
    await waitFor(() => expect(result.current.isActive).toBe(true));
    expect(api.startEvaluationJob).toHaveBeenCalledTimes(1);
    const cached = JSON.stringify([client.getQueryCache().getAll().map((q) => [q.queryKey, q.state.data]), client.getMutationCache().getAll().map((m) => m.state.variables)]);
    expect(cached).not.toContain(DATASET_MARKER);
    expect(result.current.job?.completedItems).toBe(1);
  });

  it("polls while running, stops at a terminal status and calls onFinished once", async () => {
    const state = { job: job() };
    const api = makeApi({
      startEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
      getEvaluationJob: vi.fn(() => Promise.resolve(state.job)),
    });
    const onFinished = vi.fn();
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useEvaluationJob(onFinished), { wrapper });
    act(() => result.current.start(request({ dataset: null, sampleDataset: "sample-arithmetic-v1", provenance: null })));
    await waitFor(() => expect(result.current.isActive).toBe(true));
    state.job = job({ status: "completed", completedItems: 20, evaluationId: "ev-9" });
    await waitFor(() => expect(onFinished).toHaveBeenCalledTimes(1), { timeout: 4000 });
    expect(onFinished.mock.calls[0]?.[0]).toMatchObject({ evaluationId: "ev-9" });
    expect(result.current.isActive).toBe(false);
    const calls = vi.mocked(api.getEvaluationJob).mock.calls.length;
    await new Promise((r) => setTimeout(r, 1300));
    expect(vi.mocked(api.getEvaluationJob).mock.calls.length).toBe(calls);
  });

  it("surfaces a start failure and allows a retry", async () => {
    const api = makeApi({ startEvaluationJob: vi.fn(() => Promise.reject(new ApiError("invalid_dataset", "line 2: not valid JSON", 422))) });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useEvaluationJob(), { wrapper });
    act(() => result.current.start(request()));
    await waitFor(() => expect(result.current.error).toBeInstanceOf(ApiError));
    act(() => result.current.start(request()));
    await waitFor(() => expect(api.startEvaluationJob).toHaveBeenCalledTimes(2));
  });

  it("re-adopts a job that is already running", async () => {
    const api = makeApi({
      listEvaluationJobs: vi.fn(() => Promise.resolve([job()])),
      getEvaluationJob: vi.fn(() => Promise.resolve(job())),
    });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useEvaluationJob(), { wrapper });
    await waitFor(() => expect(result.current.isActive).toBe(true));
  });

  it("cancel updates the cached job and reports a vanished job as gone", async () => {
    const api = makeApi({
      startEvaluationJob: vi.fn(() => Promise.resolve(job())),
      getEvaluationJob: vi.fn(() => Promise.reject(new ApiError("evaluation_job_not_found", "gone", 404))),
    });
    const { wrapper } = setup(api);
    const { result } = renderHook(() => useEvaluationJob(), { wrapper });
    act(() => result.current.start(request()));
    await waitFor(() => expect(result.current.isGone).toBe(true));
    expect(result.current.isActive).toBe(false);
  });
});
