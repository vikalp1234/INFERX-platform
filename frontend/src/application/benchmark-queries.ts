import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isMatrixActive, type MatrixInput, type MatrixResult } from "../domain/matrix";
import type { Baseline, CostResult, RegressionResult } from "../domain/regression";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../domain/api-error";
import { type BenchmarkComparison, type BenchmarkJob, type BenchmarkPage, type BenchmarkRecord, type BenchmarkRequest, isJobActive } from "../domain/benchmark";
import { useApi } from "./api-context";

const LIST_KEY = "benchmarks";

export function useBenchmarks(params: { limit: number; offset: number }) {
  const api = useApi();
  return useQuery<BenchmarkPage>({
    queryKey: [LIST_KEY, api.mode, params.limit, params.offset],
    queryFn: () => api.listBenchmarks(params),
  });
}

export function useBenchmark(id: string | null) {
  const api = useApi();
  return useQuery<BenchmarkRecord>({
    queryKey: ["benchmark", api.mode, id],
    queryFn: () => api.getBenchmark(id as string),
    enabled: id !== null,
    retry: false,
  });
}

export function useComparison(a: string | null, b: string | null) {
  const api = useApi();
  const enabled = a !== null && b !== null && a !== b;
  return useQuery<BenchmarkComparison>({
    queryKey: ["benchmark-compare", api.mode, a, b],
    queryFn: () => api.compareBenchmarks(a as string, b as string),
    enabled,
    retry: false,
  });
}

const POLL_MS = 1000;

/** Runs benchmarks as background jobs: single-flight start, polling, cancel, and re-adopting a
 * job that is already running (for example after a page reload). `onFinished` is called once per
 * tracked job when it reaches a terminal status. */
export function useBenchmarkJob(onFinished?: (job: BenchmarkJob) => void) {
  const api = useApi();
  const client = useQueryClient();
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [elapsedSeconds, setElapsed] = useState(0);
  const starting = useRef(false);
  // True from the moment a start is requested (or a running job is adopted) until the job ends.
  // A ref, because a second click can arrive before React re-renders with the new state.
  const busy = useRef(false);
  const cancelling = useRef(false);
  const notified = useRef<string | null>(null);
  const onFinishedRef = useRef(onFinished);
  useEffect(() => {
    onFinishedRef.current = onFinished;
  });

  useEffect(() => {
    let live = true;
    api
      .listBenchmarkJobs()
      .then((jobs) => {
        const active = jobs.find(isJobActive);
        if (live && active) {
          busy.current = true;
          notified.current = null;
          setJobId(active.jobId);
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api]);

  const query = useQuery<BenchmarkJob>({
    queryKey: ["benchmark-job", api.mode, jobId],
    queryFn: () => api.getBenchmarkJob(jobId as string),
    enabled: jobId !== null,
    retry: false,
    refetchInterval: (q) => (isJobActive(q.state.data) ? POLL_MS : false),
    refetchIntervalInBackground: false,
  });
  const job = query.data ?? null;
  const active = isJobActive(job);
  const pending = jobId !== null && query.isPending;
  const gone = query.isError && query.error instanceof ApiError && query.error.code === "benchmark_job_not_found";

  const createdAtMs = job?.createdAt.getTime();
  useEffect(() => {
    if (!active) return;
    // Measured from the job's own start so a re-adopted job shows its real age (same-machine
    // clocks; clamped at 0 if the server clock is ahead).
    const started = createdAtMs !== undefined && Number.isFinite(createdAtMs) ? createdAtMs : Date.now();
    const tick = () => setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    const timer = setInterval(tick, 500);
    return () => clearInterval(timer);
  }, [active, createdAtMs]);

  const terminal = job !== null && !active;
  useEffect(() => {
    if (terminal || gone) busy.current = false;
  }, [terminal, gone]);
  useEffect(() => {
    if (!terminal || job === null || notified.current === job.jobId) return;
    notified.current = job.jobId;
    void client.invalidateQueries({ queryKey: [LIST_KEY] });
    onFinishedRef.current?.(job);
  }, [terminal, job, client]);

  const start = (req: BenchmarkRequest) => {
    // After a 404 the cached data still says `running`; `gone` must win or Run would stay dead.
    if (starting.current || busy.current || (active && !gone) || pending) return;
    starting.current = true;
    busy.current = true;
    setError(null);
    setElapsed(0);
    api
      .startBenchmarkJob(req)
      .then((started) => {
        notified.current = null;
        setJobId(started.jobId);
      })
      .catch((err: unknown) => {
        busy.current = false;
        setError(err);
      })
      .finally(() => {
        starting.current = false;
      });
  };

  const cancel = () => {
    if (cancelling.current || jobId === null || !active) return;
    cancelling.current = true;
    api
      .cancelBenchmarkJob(jobId)
      .then((updated) => client.setQueryData(["benchmark-job", api.mode, jobId], updated))
      .catch((err: unknown) => setError(err))
      .finally(() => {
        cancelling.current = false;
      });
  };

  return { start, cancel, job: gone ? null : job, isActive: (active || pending) && !gone, isGone: gone, elapsedSeconds, error };
}

export function useDeleteBenchmark() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => api.deleteBenchmark(id),
    onSettled: () => client.invalidateQueries({ queryKey: [LIST_KEY] }),
  });
}

export function useBaselines() {
  const api = useApi();
  return useQuery<Baseline[]>({
    queryKey: ["baselines", api.mode],
    queryFn: () => api.listBaselines(),
    retry: false,
  });
}

export function useSaveBaseline() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<Baseline, Error, { name: string; benchmarkId: string }>({
    mutationFn: ({ name, benchmarkId }) => api.putBaseline(name, benchmarkId),
    onSuccess: () => client.invalidateQueries({ queryKey: ["baselines"] }),
  });
}

export function useRegressionCheck() {
  const api = useApi();
  return useMutation<RegressionResult, Error, { baseline: string; candidate: string; tolerancePercent: number }>({
    mutationFn: ({ baseline, candidate, tolerancePercent }) => api.checkRegression(baseline, candidate, tolerancePercent),
  });
}

export function useCostEstimate() {
  const api = useApi();
  return useMutation<CostResult, Error, { benchmarkId: string; hourlyPrice: number; currency: string }>({
    mutationFn: ({ benchmarkId, hourlyPrice, currency }) => api.estimateCost(benchmarkId, hourlyPrice, currency),
  });
}

const MATRICES_KEY = "matrices";

export function useStartMatrix() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<MatrixResult, Error, MatrixInput>({
    mutationFn: (input) => api.startMatrix(input),
    // Not returned: the new matrix is shown at once, not after the list has refreshed.
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: [MATRICES_KEY] });
    },
  });
}

/** Stored matrices, newest first, so one survives a reload or a visit to another page. */
export function useMatrixList() {
  const api = useApi();
  return useQuery<MatrixResult[]>({
    queryKey: [MATRICES_KEY, api.mode],
    queryFn: () => api.listMatrices(),
    retry: false,
    refetchInterval: (q) => (q.state.data?.some(isMatrixActive) ? POLL_MS : false),
    refetchIntervalInBackground: false,
  });
}

/** One matrix, refreshed while it is queued or running. */
export function useMatrix(matrixId: string | null) {
  const api = useApi();
  const client = useQueryClient();
  const query = useQuery<MatrixResult>({
    queryKey: ["matrix", api.mode, matrixId],
    queryFn: () => api.getMatrix(matrixId as string),
    enabled: matrixId !== null,
    retry: false,
    refetchInterval: (q) => (isMatrixActive(q.state.data) ? POLL_MS : false),
    refetchIntervalInBackground: false,
  });
  // Each finished variant is a new benchmark record: the history and the list are then stale.
  const status = query.data?.status;
  const finished = query.data?.variants.filter((v) => v.status === "completed").length ?? 0;
  useEffect(() => {
    if (status === undefined) return;
    void client.invalidateQueries({ queryKey: [LIST_KEY] });
    void client.invalidateQueries({ queryKey: [MATRICES_KEY] });
  }, [client, status, finished]);
  return query;
}

export function useCancelMatrix() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<MatrixResult, Error, string>({
    mutationFn: (matrixId) => api.cancelMatrix(matrixId),
    onSuccess: (matrix) => client.setQueryData(["matrix", api.mode, matrix.matrixId], matrix),
  });
}

export function useDeleteMatrix() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: async (matrixId) => {
      try {
        await api.deleteMatrix(matrixId);
      } catch (error) {
        // Already gone is what was asked for.
        if (!(error instanceof ApiError && error.code === "matrix_not_found")) throw error;
      }
    },
    onSuccess: (_, matrixId) => {
      // Forget it here too: a list that fails to refresh must not bring it back.
      client.setQueryData<MatrixResult[]>([MATRICES_KEY, api.mode], (all) => all?.filter((m) => m.matrixId !== matrixId));
      client.removeQueries({ queryKey: ["matrix", api.mode, matrixId] });
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: [MATRICES_KEY] });
    },
  });
}
