import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../domain/api-error";
import type { ExportedFile } from "../domain/benchmark";
import { type Experiment, type ExperimentPage, type ExperimentRequest, type ExperimentResults, type ExperimentRun, isRunActive } from "../domain/experiment";
import { useApi } from "./api-context";

const LIST_KEY = "experiments";
const RESULTS_KEY = "experiment-results";
const POLL_MS = 1000;

export function useExperiments(params: { limit: number; offset: number }) {
  const api = useApi();
  return useQuery<ExperimentPage>({
    queryKey: [LIST_KEY, api.mode, params.limit, params.offset],
    queryFn: () => api.listExperiments(params),
  });
}

export function useExperimentResults(experimentId: string | null, runId: string | null) {
  const api = useApi();
  return useQuery<ExperimentResults>({
    queryKey: [RESULTS_KEY, api.mode, experimentId, runId],
    queryFn: () => api.getExperimentResults(experimentId as string, runId ?? undefined),
    enabled: experimentId !== null,
    retry: false,
  });
}

export function useCreateExperiment() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<Experiment, Error, ExperimentRequest>({
    mutationFn: (req) => api.createExperiment(req),
    onSettled: () => client.invalidateQueries({ queryKey: [LIST_KEY] }),
  });
}

export function useDeleteExperiment() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => api.deleteExperiment(id),
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: [LIST_KEY] });
      await client.invalidateQueries({ queryKey: [RESULTS_KEY] });
    },
  });
}

export function useExperimentReport() {
  const api = useApi();
  return {
    download: (experimentId: string, format: "md" | "html", runId?: string): Promise<ExportedFile> => api.exportExperimentReport(experimentId, format, runId),
  };
}

/** Runs an experiment in the background: single-flight start, polling while active, cancel, and
 * re-adopting a run that is already going (for example after a page reload). The prompt text is
 * handed to the port and never stored here. `onFinished` fires once per tracked run. */
export function useExperimentRun(onFinished?: (run: ExperimentRun) => void) {
  const api = useApi();
  const client = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [elapsedSeconds, setElapsed] = useState(0);
  const starting = useRef(false);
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
      .listActiveExperimentRuns()
      .then((runs) => {
        const active = runs.find(isRunActive);
        if (live && active) {
          busy.current = true;
          notified.current = null;
          setRunId(active.runId);
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api]);

  const query = useQuery<ExperimentRun>({
    queryKey: ["experiment-run", api.mode, runId],
    queryFn: () => api.getExperimentRun(runId as string),
    enabled: runId !== null,
    retry: false,
    refetchInterval: (q) => (isRunActive(q.state.data) ? POLL_MS : false),
    refetchIntervalInBackground: false,
  });
  const run = query.data ?? null;
  const active = isRunActive(run);
  const pending = runId !== null && query.isPending;
  const gone = query.isError && query.error instanceof ApiError && query.error.code === "experiment_run_not_found";

  const createdAtMs = run?.createdAt.getTime();
  useEffect(() => {
    if (!active) return;
    const started = createdAtMs !== undefined && Number.isFinite(createdAtMs) ? createdAtMs : Date.now();
    const tick = () => setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    const timer = setInterval(tick, 500);
    return () => clearInterval(timer);
  }, [active, createdAtMs]);

  const terminal = run !== null && !active;
  useEffect(() => {
    if (terminal || gone) busy.current = false;
  }, [terminal, gone]);
  useEffect(() => {
    if (!terminal || run === null || notified.current === run.runId) return;
    notified.current = run.runId;
    void client.invalidateQueries({ queryKey: [LIST_KEY] });
    void client.invalidateQueries({ queryKey: [RESULTS_KEY] });
    onFinishedRef.current?.(run);
  }, [terminal, run, client]);

  const start = (experimentId: string, prompt: string | null) => {
    // After a 404 the cached data still says `running`; `gone` must win or Run would stay dead.
    if (starting.current || busy.current || (active && !gone) || pending) return;
    starting.current = true;
    busy.current = true;
    setError(null);
    setElapsed(0);
    api
      .startExperimentRun(experimentId, prompt)
      .then((started) => {
        notified.current = null;
        setRunId(started.runId);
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
    if (cancelling.current || runId === null || !active) return;
    cancelling.current = true;
    api
      .cancelExperimentRun(runId)
      .then((updated) => client.setQueryData(["experiment-run", api.mode, runId], updated))
      .catch((err: unknown) => setError(err))
      .finally(() => {
        cancelling.current = false;
      });
  };

  return { start, cancel, run: gone ? null : run, isActive: (active || pending) && !gone, isGone: gone, elapsedSeconds, error };
}
