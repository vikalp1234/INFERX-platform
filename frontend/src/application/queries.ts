import { QueryClient, useQuery } from "@tanstack/react-query";
import type { ModelStatus } from "../domain/model";
import type { SystemResources } from "../domain/resources";
import type { RunDetail, RunPage, RunQuery } from "../domain/run";
import { useApi } from "./api-context";

export const MODEL_STATUS_KEY = ["model-status"] as const;
export const POLL_INTERVAL_MS = 2000;

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: 1, refetchIntervalInBackground: false } },
  });
}

/** Polls while mounted and the tab is visible (TanStack pauses interval refetches when hidden). */
export function useModelStatus() {
  const api = useApi();
  return useQuery<ModelStatus>({
    queryKey: [...MODEL_STATUS_KEY, api.mode],
    queryFn: () => api.getModelStatus(),
    refetchInterval: POLL_INTERVAL_MS,
    refetchIntervalInBackground: false,
  });
}

export function useRuns(query: RunQuery) {
  const api = useApi();
  return useQuery<RunPage>({
    queryKey: ["runs", api.mode, query.limit, query.offset, query.status ?? null],
    queryFn: () => api.listRuns(query),
    refetchOnWindowFocus: true,
  });
}

export function useRun(id: string | null) {
  const api = useApi();
  return useQuery<RunDetail>({
    queryKey: ["run", api.mode, id],
    queryFn: () => api.getRun(id as string),
    enabled: id !== null,
    retry: false,
  });
}

/** A snapshot on demand: no polling and no refetch on focus; the Refresh button refetches. */
export function useSystemResources() {
  const api = useApi();
  return useQuery<SystemResources>({
    queryKey: ["system-resources", api.mode],
    queryFn: () => api.getSystemResources(),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  });
}
