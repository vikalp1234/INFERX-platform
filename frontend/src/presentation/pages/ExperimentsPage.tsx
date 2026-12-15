import { useId, useRef, useState } from "react";
import { useApi } from "../../application/api-context";
import { useCreateExperiment, useDeleteExperiment, useExperimentResults, useExperimentRun, useExperiments } from "../../application/experiment-queries";
import { useModelStatus } from "../../application/queries";
import { ApiError } from "../../domain/api-error";
import { capabilityReason } from "../../domain/engine";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorAlert, toFailure } from "../components/ErrorAlert";
import { ExperimentResultsView } from "../components/ExperimentResultsView";
import { ExperimentForm } from "../components/ExperimentForm";
import { ExperimentList } from "../components/ExperimentList";
import { ExperimentRunPanel } from "../components/ExperimentRunPanel";

const DEMO_REASON = "Experiments cannot be created or run in demo mode.";
const PAGE = { limit: 50, offset: 0 };

export function ExperimentsPage() {
  const api = useApi();
  const id = useId();
  const demo = api.mode === "demo";
  const list = useExperiments(PAGE);
  const create = useCreateExperiment();
  const runner = useExperimentRun();
  const status = useModelStatus();
  const [selected, setSelected] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const results = useExperimentResults(selected, null);
  const remove = useDeleteExperiment();
  const items = list.data?.items ?? [];
  const current = items.find((e) => e.experimentId === selected) ?? null;
  const modelLoaded = status.data?.loaded === true;
  const engine = status.data?.engine ?? null;
  const runReason = demo
    ? DEMO_REASON
    : !modelLoaded
      ? "Load the model first (see the Model registry page); experiments need a loaded model."
      : (capabilityReason(engine, "token_timings") ?? (current?.kind === "context_sweep" ? capabilityReason(engine, "kv_cache_estimate") : null));

  return (
    <div className="grid grid-cols-1 gap-8">
      <h1 className="text-2xl font-bold">Experiments</h1>
      <p className="m-0 text-sm">
        An experiment is a saved question plus a measurement protocol. Each run executes on the server one at a time, and every point is an ordinary benchmark record. Results show measurements from one machine; they are not a statistical significance test.
      </p>
      <ExperimentForm disabledReason={demo ? DEMO_REASON : null} onSubmit={(req) => create.mutate(req, { onSuccess: (e) => setSelected(e.experimentId) })} />
      {create.isError ? <ErrorAlert failure={toFailure(create.error)} /> : null}

      <section aria-labelledby={`${id}-list`} className="grid grid-cols-1 gap-3">
        <h2 id={`${id}-list`} className="text-xl font-semibold">
          Saved experiments
        </h2>
        {list.isPending ? <p aria-busy="true">Loading experiments…</p> : null}
        {list.isError ? <ErrorAlert failure={toFailure(list.error)} /> : null}
        {list.isSuccess && items.length === 0 ? <p>No experiments yet — create one above.</p> : null}
        {items.length > 0 ? <ExperimentList items={items} selectedId={selected} onSelect={setSelected} /> : null}
      </section>

      <ExperimentRunPanel experiment={current} runner={runner} disabledReason={runReason} />

      {selected !== null && results.isPending ? <p aria-busy="true">Loading results…</p> : null}
      {results.isError && results.error instanceof ApiError && results.error.code === "experiment_run_not_found" ? <p role="status">This experiment has no runs yet — run it above.</p> : null}
      {results.isError && !(results.error instanceof ApiError && results.error.code === "experiment_run_not_found") ? <ErrorAlert failure={toFailure(results.error)} /> : null}
      {results.isSuccess && selected !== null ? (
        <ExperimentResultsView
          results={results.data}
          demo={demo}
          canDelete={!demo && !runner.isActive}
          deleteReason={demo ? "Experiments cannot be deleted in demo mode." : runner.isActive ? "Deleting is disabled while a run is active." : null}
          onDelete={() => setConfirming(true)}
          deleteRef={deleteRef}
          getReport={(format) => api.exportExperimentReport(selected, format, results.data.run.runId)}
        />
      ) : null}
      {remove.isError ? <ErrorAlert failure={toFailure(remove.error)} /> : null}
      {confirming ? (
        <ConfirmDialog
          title="Delete this experiment?"
          description={`Delete this experiment, its runs and the ${results.data?.points.length ?? 0} benchmark record(s) its points produced? This cannot be undone.`}
          confirmLabel="Delete"
          onConfirm={() => {
            const target = selected;
            setConfirming(false);
            if (target !== null) remove.mutate(target, { onSuccess: () => setSelected(null) });
          }}
          onCancel={() => setConfirming(false)}
          returnFocusTo={deleteRef}
        />
      ) : null}
    </div>
  );
}
