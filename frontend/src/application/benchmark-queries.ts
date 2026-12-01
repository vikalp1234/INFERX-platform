import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { BenchmarkComparison, BenchmarkPage, BenchmarkRecord, BenchmarkRequest } from "../domain/benchmark";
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

/** One in-flight benchmark at a time. Exposes whole elapsed seconds while it runs. */
export function useRunBenchmark() {
  const api = useApi();
  const client = useQueryClient();
  const inFlight = useRef(false);
  const [elapsedSeconds, setElapsed] = useState(0);
  const mutation = useMutation<BenchmarkRecord, Error, BenchmarkRequest>({
    mutationFn: (req) => api.runBenchmark(req),
    onSettled: () => client.invalidateQueries({ queryKey: [LIST_KEY] }),
  });
  const isRunning = mutation.isPending;

  useEffect(() => {
    if (!isRunning) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 500);
    return () => clearInterval(timer);
  }, [isRunning]);

  const run = (req: BenchmarkRequest, onDone?: (record: BenchmarkRecord) => void) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setElapsed(0);
    mutation.mutate(req, {
      onSuccess: (record) => onDone?.(record),
      onSettled: () => {
        inFlight.current = false;
      },
    });
  };
  return { run, isRunning, elapsedSeconds, error: mutation.error };
}

export function useDeleteBenchmark() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => api.deleteBenchmark(id),
    onSettled: () => client.invalidateQueries({ queryKey: [LIST_KEY] }),
  });
}
