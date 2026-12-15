import { useId, useState } from "react";
import { useApi } from "../../application/api-context";
import { useCreateExperiment, useExperimentRun, useExperiments } from "../../application/experiment-queries";
import { useModelStatus } from "../../application/queries";
import { ErrorAlert, toFailure } from "../components/ErrorAlert";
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
  const items = list.data?.items ?? [];
  const current = items.find((e) => e.experimentId === selected) ?? null;
  const modelLoaded = status.data?.loaded === true;
  const runReason = demo ? DEMO_REASON : !modelLoaded ? "Load the model first (see the Model registry page); experiments need a loaded model." : null;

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
    </div>
  );
}
