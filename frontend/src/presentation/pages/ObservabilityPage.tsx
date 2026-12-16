import { useId, useState } from "react";
import { useApi } from "../../application/api-context";
import { useFailureEvents, useObservabilitySummary } from "../../application/observability-queries";
import { useModelStatus } from "../../application/queries";
import { ErrorAlert, toFailure } from "../components/ErrorAlert";
import { ErrorCodesPanel, LatencyPanel, ModelOpsPanel, RecentFailuresPanel, RequestsPanel, RightNowPanel } from "../components/ObservabilityPanels";
import { SystemResourcesCard } from "../components/SystemResourcesCard";

const EVENT_LIMIT = 50;

export function ObservabilityPage() {
  const api = useApi();
  const id = useId();
  const demo = api.mode === "demo";
  const [auto, setAuto] = useState(false);
  const summary = useObservabilitySummary(auto && !demo);
  const events = useFailureEvents(EVENT_LIMIT, auto && !demo);
  const status = useModelStatus();
  const refresh = () => {
    void summary.refetch();
    void events.refetch();
  };

  return (
    <div className="grid grid-cols-1 gap-6">
      <h1 className="text-2xl font-bold">Observability</h1>
      <p className="m-0 text-sm">Figures cover this server process since it started and reset on restart. They contain counts and timings only, never prompt or generated text.</p>
      {demo ? <p className="m-0 text-sm">Demo data: invented for illustration, not measurements</p> : null}
      <div className="flex flex-wrap items-center gap-4">
        <button type="button" onClick={refresh} disabled={summary.isFetching || events.isFetching} className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Refresh metrics
        </button>
        <label htmlFor={`${id}-auto`} className="flex items-center gap-2 text-sm">
          <input id={`${id}-auto`} type="checkbox" checked={auto && !demo} disabled={demo} onChange={(e) => setAuto(e.target.checked)} />
          Auto-refresh every 5 s
        </label>
        {demo ? <span className="text-sm">Auto-refresh is unavailable in demo mode (the figures are fixed).</span> : null}
      </div>

      {summary.isPending ? <p aria-busy="true">Loading metrics…</p> : null}
      {summary.isError ? <ErrorAlert failure={toFailure(summary.error)} /> : null}
      {summary.data ? (
        <>
          <RightNowPanel summary={summary.data} modelState={status.data?.state ?? null} />
          <RequestsPanel summary={summary.data} />
          <ErrorCodesPanel summary={summary.data} />
          <LatencyPanel summary={summary.data} />
          <ModelOpsPanel summary={summary.data} />
        </>
      ) : null}
      {events.isError ? <ErrorAlert failure={toFailure(events.error)} /> : null}
      {summary.data || events.data ? <RecentFailuresPanel page={events.data} /> : null}
      <SystemResourcesCard />
    </div>
  );
}
