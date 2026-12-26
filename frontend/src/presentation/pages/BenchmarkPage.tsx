import { useId, useRef, useState } from "react";
import { useApi } from "../../application/api-context";
import { useBenchmark, useBenchmarks, useBenchmarkJob, useComparison, useDeleteBenchmark } from "../../application/benchmark-queries";
import { useModelStatus } from "../../application/queries";
import { jobFailureMessage } from "../../domain/benchmark";
import { formatDateTime } from "../../domain/format";
import type { Provenance } from "../../domain/provenance";
import { BenchmarkDetail } from "../components/BenchmarkDetail";
import { BenchmarkForm } from "../components/BenchmarkForm";
import { ComparisonView } from "../components/ComparisonView";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorAlert, toFailure } from "../components/ErrorAlert";
import { CostPanel } from "../components/CostPanel";
import { MatrixPanel } from "../components/MatrixPanel";
import { MetricValue } from "../components/MetricValue";
import { RegressionPanel } from "../components/RegressionPanel";

const DEMO_REASON = "Benchmarks cannot be run in demo mode.";
const MATRIX_DEMO_REASON = "Precision matrices are unavailable in demo mode.";
const ANALYSIS_DEMO_REASON = "Regression checks and cost estimates are unavailable in demo mode.";
const PAGE = { limit: 50, offset: 0 };

export function BenchmarkPage() {
  const api = useApi();
  const id = useId();
  const list = useBenchmarks(PAGE);
  const [selected, setSelected] = useState<string | null>(null);
  const [a, setA] = useState<string>("");
  const [b, setB] = useState<string>("");
  const [confirming, setConfirming] = useState(false);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const detail = useBenchmark(selected);
  const comparison = useComparison(a || null, b || null);
  const runner = useBenchmarkJob((finished) => {
    if (finished.benchmarkId) setSelected(finished.benchmarkId);
  });
  const remove = useDeleteBenchmark();
  const status = useModelStatus();
  const demo = api.mode === "demo";
  const items = list.data?.items ?? [];
  const provenance: Provenance = demo ? "demo" : "measured";

  const confirmDelete = () => {
    const target = selected;
    setConfirming(false);
    if (target === null) return;
    remove.mutate(target, {
      onSuccess: () => {
        setSelected(null);
        if (a === target) setA("");
        if (b === target) setB("");
      },
    });
  };

  return (
    <div className="grid grid-cols-1 gap-8">
      <h1 className="text-2xl font-bold">Benchmark Lab</h1>
      <BenchmarkForm
        running={runner.isActive}
        progress={runner.job ? { done: runner.job.completedRuns, total: runner.job.totalRuns, attempt: runner.job.attempts } : null}
        elapsedSeconds={runner.elapsedSeconds}
        onCancel={runner.cancel}
        disabledReason={demo ? DEMO_REASON : null}
        onSubmit={runner.start}
        engine={status.data?.engine ?? null}
      />
      {runner.isGone ? <p role="status">The benchmark job is no longer available (the server may have restarted). Check the history below.</p> : null}
      {runner.job && runner.job.status === "failed" ? <p role="status">{jobFailureMessage(runner.job.errorCode)}</p> : null}
      {runner.error ? <ErrorAlert failure={toFailure(runner.error)} /> : null}

      <section aria-labelledby={`${id}-hist`} className="grid grid-cols-1 gap-3">
        <h2 id={`${id}-hist`} className="text-xl font-semibold">
          History
        </h2>
        {list.isPending ? <p aria-busy="true">Loading benchmarks…</p> : null}
        {list.isError ? <ErrorAlert failure={toFailure(list.error)} /> : null}
        {list.isSuccess && items.length === 0 ? <p>No benchmarks yet — run a small one above.</p> : null}
        {items.length > 0 ? (
          <div className="relative overflow-x-auto">
            <table aria-label="Benchmark history" className="w-full text-left text-sm">
              <thead>
                <tr>
                  {["Time", "Label", "Protocol", "Status", "Runs", "Model", "TTFT mean", ""].map((h, i) => (
                    <th key={`${h}-${i}`} scope="col" className="px-2 py-1">
                      {h || <span className="sr-only">Actions</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.benchmarkId} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="px-2 py-1 whitespace-nowrap">{formatDateTime(r.createdAt)}</td>
                    <td className="px-2 py-1">{r.label ?? "—"}</td>
                    <td className="px-2 py-1 break-all">{r.protocolVersion ?? "legacy"}</td>
                    <td className="px-2 py-1">{r.status}</td>
                    <td className="px-2 py-1">
                      {r.observations.length} / {r.measuredRuns}
                    </td>
                    <td className="px-2 py-1 break-all">{r.modelId}</td>
                    <td className="px-2 py-1">
                      <MetricValue metric={{ value: r.summaries.ttft_ms.mean, provenance: r.source === "demo" ? "demo" : "measured" }} unit="ms" label="TTFT mean" />
                    </td>
                    <td className="px-2 py-1">
                      <button type="button" onClick={() => setSelected(r.benchmarkId)} aria-label={`View ${r.label ?? r.benchmarkId}`} className="rounded border px-2 py-1" style={{ borderColor: "var(--border)" }}>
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
      {detail.isSuccess ? (
        <BenchmarkDetail
          record={detail.data}
          exportFile={(format) => api.exportBenchmark(detail.data.benchmarkId, format)}
          canDelete={!demo}
          deleteReason={demo ? "Benchmarks cannot be deleted in demo mode." : null}
          onDelete={() => setConfirming(true)}
          deleteRef={deleteRef}
        />
      ) : null}
      {remove.isError ? <ErrorAlert failure={toFailure(remove.error)} /> : null}
      {detail.isSuccess ? (
        <>
          <RegressionPanel benchmarkId={detail.data.benchmarkId} disabledReason={demo ? ANALYSIS_DEMO_REASON : null} />
          <CostPanel benchmarkId={detail.data.benchmarkId} disabledReason={demo ? ANALYSIS_DEMO_REASON : null} />
        </>
      ) : null}
      <MatrixPanel disabledReason={demo ? MATRIX_DEMO_REASON : null} />

      {items.length >= 2 ? (
        <section aria-labelledby={`${id}-cmp`} className="grid grid-cols-1 gap-3">
          <h2 id={`${id}-cmp`} className="text-xl font-semibold">
            Compare two benchmarks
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
                    <option key={r.benchmarkId} value={r.benchmarkId}>
                      {r.label ?? r.benchmarkId}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          {a && b && a === b ? <p>Pick two different benchmarks.</p> : null}
          {comparison.isError ? <ErrorAlert failure={toFailure(comparison.error)} /> : null}
          {comparison.isSuccess ? <ComparisonView comparison={comparison.data} provenance={provenance} /> : null}
        </section>
      ) : null}

      {confirming ? (
        <ConfirmDialog title="Delete this benchmark?" description="The record and its raw observations are removed permanently. This cannot be undone." confirmLabel="Delete" onConfirm={confirmDelete} onCancel={() => setConfirming(false)} returnFocusTo={deleteRef} />
      ) : null}
    </div>
  );
}
