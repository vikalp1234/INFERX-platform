import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../domain/api-error";
import { type EvaluationComparison, type EvaluationJob, type EvaluationPage, type EvaluationRecord, type EvaluationRequest, type EvaluatorInfo, type SampleDataset, isEvaluationJobActive } from "../domain/evaluation";
import { useApi } from "./api-context";

const LIST_KEY = "evaluations";
const POLL_MS = 1000;

export function useEvaluators() {
  const api = useApi();
  return useQuery<EvaluatorInfo[]>({ queryKey: ["evaluators", api.mode], queryFn: () => api.listEvaluators(), staleTime: Infinity });
}

export function useSampleDatasets() {
  const api = useApi();
  return useQuery<SampleDataset[]>({ queryKey: ["evaluation-samples", api.mode], queryFn: () => api.listSampleDatasets(), staleTime: Infinity });
}

export function useEvaluations(params: { limit: number; offset: number }) {
  const api = useApi();
  return useQuery<EvaluationPage>({ queryKey: [LIST_KEY, api.mode, params.limit, params.offset], queryFn: () => api.listEvaluations(params) });
}

export function useEvaluation(id: string | null) {
  const api = useApi();
  return useQuery<EvaluationRecord>({ queryKey: ["evaluation", api.mode, id], queryFn: () => api.getEvaluation(id as string), enabled: id !== null, retry: false });
}

export function useEvaluationComparison(a: string | null, b: string | null) {
  const api = useApi();
  const enabled = a !== null && b !== null && a !== b;
  return useQuery<EvaluationComparison>({ queryKey: ["evaluation-compare", api.mode, a, b], queryFn: () => api.compareEvaluations(a as string, b as string), enabled, retry: false });
}

/** Runs an evaluation as a background job: single-flight start, polling, cancel and re-adopting a
 * job already running. The request (which may hold dataset text) goes straight to the port; it is
 * never kept in state, refs, query keys or mutation variables. */
export function useEvaluationJob(onFinished?: (job: EvaluationJob) => void) {
  const api = useApi();
  const client = useQueryClient();
  const [jobId, setJobId] = useState<string | null>(null);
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
      .listEvaluationJobs()
      .then((jobs) => {
        const active = jobs.find(isEvaluationJobActive);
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

  const query = useQuery<EvaluationJob>({
    queryKey: ["evaluation-job", api.mode, jobId],
    queryFn: () => api.getEvaluationJob(jobId as string),
    enabled: jobId !== null,
    retry: false,
    refetchInterval: (q) => (isEvaluationJobActive(q.state.data) ? POLL_MS : false),
    refetchIntervalInBackground: false,
  });
  const job = query.data ?? null;
  const active = isEvaluationJobActive(job);
  const pending = jobId !== null && query.isPending;
  const gone = query.isError && query.error instanceof ApiError && query.error.code === "evaluation_job_not_found";

  const createdAtMs = job?.createdAt.getTime();
  useEffect(() => {
    if (!active) return;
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

  const start = (req: EvaluationRequest) => {
    if (starting.current || busy.current || (active && !gone) || pending) return;
    starting.current = true;
    busy.current = true;
    setError(null);
    setElapsed(0);
    api
      .startEvaluationJob(req)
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
      .cancelEvaluationJob(jobId)
      .then((updated) => client.setQueryData(["evaluation-job", api.mode, jobId], updated))
      .catch((err: unknown) => setError(err))
      .finally(() => {
        cancelling.current = false;
      });
  };

  return { start, cancel, job: gone ? null : job, isActive: (active || pending) && !gone, isGone: gone, elapsedSeconds, error };
}
