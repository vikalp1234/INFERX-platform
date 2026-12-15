import { useId, useState } from "react";
import { useApi } from "../../application/api-context";
import { useEvaluation, useEvaluationComparison, useEvaluationJob, useEvaluations, useEvaluators, useSampleDatasets } from "../../application/evaluation-queries";
import { useModelStatus } from "../../application/queries";
import { formatDateTime } from "../../domain/format";
import { ErrorAlert, toFailure } from "../components/ErrorAlert";
import { EvaluationForm } from "../components/EvaluationForm";
import { EvaluationComparisonView, EvaluationResults } from "../components/EvaluationResults";

const DEMO_REASON = "Evaluations cannot be run in demo mode.";
const PAGE = { limit: 50, offset: 0 };

export function EvaluationPage() {
  const api = useApi();
  const id = useId();
  const list = useEvaluations(PAGE);
  const evaluators = useEvaluators();
  const samples = useSampleDatasets();
  const status = useModelStatus();
  const [selected, setSelected] = useState<string | null>(null);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const detail = useEvaluation(selected);
  const comparison = useEvaluationComparison(a || null, b || null);
  const runner = useEvaluationJob((finished) => {
    if (finished.evaluationId) setSelected(finished.evaluationId);
  });
  const demo = api.mode === "demo";
  const items = list.data?.items ?? [];

  return (
    <div className="grid grid-cols-1 gap-8">
      <h1 className="text-2xl font-bold">Evaluation</h1>
      <EvaluationForm
        running={runner.isActive}
        progress={runner.job ? { done: runner.job.completedItems, total: runner.job.totalItems } : null}
        elapsedSeconds={runner.elapsedSeconds}
        onCancel={runner.cancel}
        disabledReason={demo ? DEMO_REASON : null}
        onSubmit={runner.start}
        engine={status.data?.engine ?? null}
        evaluators={evaluators.data ?? []}
        samples={samples.data ?? []}
      />
      {runner.isGone ? <p role="status">The evaluation job is no longer available (the server may have restarted). Check the history below.</p> : null}
      {runner.job && runner.job.status === "failed" ? <p role="status">The evaluation failed ({runner.job.errorCode ?? "unknown error"}).</p> : null}
      {runner.error ? <ErrorAlert failure={toFailure(runner.error)} /> : null}

      <section aria-labelledby={`${id}-hist`} className="grid grid-cols-1 gap-3">
        <h2 id={`${id}-hist`} className="text-xl font-semibold">
          History
        </h2>
        {demo ? <p className="m-0 text-sm">Demo data: invented for illustration, not measurements.</p> : null}
        {list.isPending ? <p aria-busy="true">Loading evaluations…</p> : null}
        {list.isError ? <ErrorAlert failure={toFailure(list.error)} /> : null}
        {list.isSuccess && items.length === 0 ? <p>No evaluations yet — run one above.</p> : null}
        {items.length > 0 ? (
          <div className="relative overflow-x-auto">
            <table aria-label="Evaluation history" className="w-full text-left text-sm">
              <thead>
                <tr>
                  {["Time", "Label", "Evaluator", "Dataset", "Status", "Mean score", ""].map((h, i) => (
                    <th key={`${h}-${i}`} scope="col" className="px-2 py-1">
                      {h || <span className="sr-only">Actions</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.evaluationId} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="px-2 py-1 whitespace-nowrap">{formatDateTime(r.createdAt)}</td>
                    <td className="px-2 py-1">{r.label ?? "—"}</td>
                    <td className="px-2 py-1">
                      {r.evaluatorName} v{r.evaluatorVersion}
                    </td>
                    <td className="px-2 py-1 break-all">{r.dataset.name}</td>
                    <td className="px-2 py-1">{r.summary.complete ? r.status : `incomplete (${r.status})`}</td>
                    <td className="px-2 py-1">{r.summary.scoreMean === null ? "—" : r.summary.scoreMean.toFixed(2)}</td>
                    <td className="px-2 py-1">
                      <button type="button" onClick={() => setSelected(r.evaluationId)} aria-label={`View ${r.label ?? r.evaluationId}`} className="rounded border px-2 py-1" style={{ borderColor: "var(--border)" }}>
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      {detail.isError ? <ErrorAlert failure={toFailure(detail.error)} /> : null}
      {detail.isSuccess ? <EvaluationResults record={detail.data} exportFile={(format) => api.exportEvaluation(detail.data.evaluationId, format)} /> : null}

      {items.length >= 2 ? (
        <section aria-labelledby={`${id}-cmp`} className="grid grid-cols-1 gap-3">
          <h2 id={`${id}-cmp`} className="text-xl font-semibold">
            Compare two evaluations
          </h2>
          <div className="flex flex-wrap gap-4">
            {[
              ["Compare A", a, setA],
              ["Compare B", b, setB],
            ].map(([label, value, set]) => (
              <label key={label as string} className="flex flex-col gap-1 font-medium">
                {label as string}
                <select value={value as string} onChange={(e) => (set as (v: string) => void)(e.target.value)} className="rounded border p-2 font-normal" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
                  <option value="">Choose…</option>
                  {items.map((r) => (
                    <option key={r.evaluationId} value={r.evaluationId}>
                      {r.label ?? r.evaluationId}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          {a && b && a === b ? <p>Pick two different evaluations.</p> : null}
          {comparison.isError ? <ErrorAlert failure={toFailure(comparison.error)} /> : null}
          {comparison.isSuccess ? <EvaluationComparisonView comparison={comparison.data} /> : null}
        </section>
      ) : null}
    </div>
  );
}
