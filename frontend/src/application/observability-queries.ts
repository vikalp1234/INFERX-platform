import { useQuery } from "@tanstack/react-query";
import type { FailureEventPage, ObservabilitySummary } from "../domain/observability";
import { useApi } from "./api-context";

const POLL_MS = 5000;

/** Poll only when the user turned auto-refresh on and the tab is visible; a background tab stays quiet. */
const pollWhen = (autoRefresh: boolean) => (autoRefresh && typeof document !== "undefined" && document.visibilityState === "visible" ? POLL_MS : false);

export function useObservabilitySummary(autoRefresh: boolean) {
  const api = useApi();
  return useQuery<ObservabilitySummary>({
    queryKey: ["observability-summary", api.mode],
    queryFn: () => api.getObservabilitySummary(),
    refetchInterval: () => pollWhen(autoRefresh),
    refetchIntervalInBackground: false,
    retry: false,
  });
}

export function useFailureEvents(limit: number, autoRefresh: boolean) {
  const api = useApi();
  return useQuery<FailureEventPage>({
    queryKey: ["observability-events", api.mode, limit],
    queryFn: () => api.listFailureEvents(limit),
    refetchInterval: () => pollWhen(autoRefresh),
    refetchIntervalInBackground: false,
    retry: false,
  });
}
