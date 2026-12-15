import { type RefObject, useId, useState } from "react";
import type { BenchmarkMetricKey, ExportedFile } from "../../domain/benchmark";
import { metricUnit } from "../../domain/benchmark-format";
import type { ExperimentResults } from "../../domain/experiment";
import { POINT_METRICS, type PointMetric, contextSeries, stripSeries } from "../../domain/experiment-chart";
import { formatBytes, formatDateTime } from "../../domain/format";
import type { Provenance } from "../../domain/provenance";
import { ContextLatencyChart } from "./ContextLatencyChart";
import { DownloadButton } from "./DownloadButton";
import { MetricValue } from "./MetricValue";
import { PointsStripChart } from "./PointsStripChart";
import { ProvenanceBadge } from "./ProvenanceBadge";
import { ResourceSummaryView } from "./ResourceSummaryView";

const LABELS: Record<PointMetric, string> = { ttft_ms: "TTFT", tpot_ms: "TPOT", total_ms: "Total" };
const SIGNIFICANCE = "Charts and tables show measurements from one machine and one model. They are not a statistical significance test and say nothing about cause.";

interface Props {
  results: ExperimentResults;
  demo: boolean;
  canDelete: boolean;
  deleteReason: string | null;
  onDelete: () => void;
  deleteRef: RefObject<HTMLButtonElement | null>;
  getReport: (format: "md" | "html") => Promise<ExportedFile>;
}

const th = "px-2 py-1";

export function ExperimentResultsView({ results, demo, canDelete, deleteReason, onDelete, deleteRef, getReport }: Props) {
  const id = useId();
  const [metric, setMetric] = useState<PointMetric>("ttft_ms");
  const { experiment, run, points, warnings } = results;
  const measured: Provenance = demo ? "demo" : "measured";
  const kvProvenance: Provenance = demo ? "demo" : "derived";
  const unit = metricUnit(metric as BenchmarkMetricKey);
  const columns = stripSeries(points, metric);
  const rows = contextSeries(points);
  const isSweep = experiment.kind === "context_sweep";

  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-4">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Results
      </h2>
      <p className="m-0 break-words">
        <strong className="break-all">{experiment.name}</strong> — {experiment.kind === "repeat" ? "Repeat a prompt" : "Context-length sweep"} — run started {formatDateTime(run.createdAt)} <ProvenanceBadge provenance={measured} />
      </p>
      <p className="m-0 text-sm break-words whitespace-pre-wrap">Question: {experiment.question}</p>

      <section aria-label="Warnings and run status" className="grid gap-2 rounded border p-3" style={{ borderColor: "var(--border)" }}>
        <h3 className="m-0 text-base font-semibold">Warnings and run status</h3>
        {run.status !== "completed" ? (
          <p role="status" className="m-0 font-medium">
            Run {run.status}: {run.pointsDone} of {run.pointsPlanned} points{run.errorCode ? ` (${run.errorCode})` : ""}. Points below are partial.
            {run.errorCode === "interrupted" ? " The server restarted during this run." : ""}
          </p>
        ) : null}
        {warnings.length === 0 ? (
          <p className="m-0 text-sm">No warnings.</p>
        ) : (
          <ul className="m-0 list-disc pl-6 text-sm">
            {warnings.map((w) => (
              <li key={w} className="break-words">
                {w}
              </li>
            ))}
          </ul>
        )}
      </section>

      {points.length === 0 ? (
        <p className="m-0">No points were recorded.</p>
      ) : (
        <>
          <div className="relative overflow-x-auto">
            <table aria-label="Points" className="w-full text-left text-sm">
              <thead>
                <tr>
                  {["Point", "Status", "Prompt tokens (observed / target)", "Runs recorded", "Stopped early", "KV-cache estimate"].map((h) => (
                    <th key={h} scope="col" className={th}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {points.map((p) => (
                  <tr key={p.pointIndex} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <th scope="row" className={`${th} font-medium break-words`}>
                      {p.label}
                    </th>
                    <td className={th}>
                      {p.benchmark.status} <ProvenanceBadge provenance={measured} />
                    </td>
                    <td className={th}>
                      {p.benchmark.promptTokens} / {p.targetPromptTokens ?? "n/a"} <ProvenanceBadge provenance={measured} />
                    </td>
                    <td className={th}>
                      {p.benchmark.observations.length} of {p.benchmark.measuredRuns}
                    </td>
                    <td className={th}>
                      {p.earlyStopRuns} of {p.benchmark.observations.length}
                    </td>
                    <td className={th}>
                      {p.kvCacheEstimateBytes === null ? (
                        "n/a"
                      ) : (
                        <>
                          {formatBytes(p.kvCacheEstimateBytes)} <ProvenanceBadge provenance={kvProvenance} />
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-metric`} className="font-medium">
              Metric
            </label>
            <select id={`${id}-metric`} value={metric} onChange={(e) => setMetric(e.target.value as PointMetric)} className="w-40 rounded border p-2" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
              {POINT_METRICS.map((m) => (
                <option key={m} value={m}>
                  {LABELS[m]}
                </option>
              ))}
            </select>
          </div>
          <div className="relative overflow-x-auto">
            <table aria-label="Statistics by point" className="w-full text-left text-sm">
              <thead>
                <tr>
                  {["Point", "n", "Min", "Mean", "Median", "p50", "p95", "p99", "Max", "Outliers (1.5×IQR, kept)"].map((h) => (
                    <th key={h} scope="col" className={th}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {points.map((p) => {
                  const s = p.benchmark.summaries[metric];
                  const cell = (value: number | null) => <MetricValue metric={{ value, provenance: measured }} unit={unit} label={LABELS[metric]} />;
                  const pct = (key: "p50" | "p95" | "p99") => {
                    const r = s.percentiles[key];
                    return r.value === null ? `insufficient samples (needs ${r.requiredN})` : cell(r.value);
                  };
                  return (
                    <tr key={p.pointIndex} className="border-t" style={{ borderColor: "var(--border)" }}>
                      <th scope="row" className={`${th} font-medium break-words`}>
                        {p.label}
                      </th>
                      <td className={th}>{s.n}</td>
                      <td className={th}>{cell(s.min)}</td>
                      <td className={th}>{cell(s.mean)}</td>
                      <td className={th}>{cell(s.median)}</td>
                      <td className={th}>{pct("p50")}</td>
                      <td className={th}>{pct("p95")}</td>
                      <td className={th}>{pct("p99")}</td>
                      <td className={th}>{cell(s.max)}</td>
                      <td className={th}>{s.outliers === null ? "n/a (needs ≥ 8 samples)" : s.outliers}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="m-0 text-xs">
            Percentiles: {results.percentileMethod}; shown only with enough samples (p50 ≥ 5, p95 ≥ 20, p99 ≥ 100). Raw observations are kept; nothing is removed.
          </p>

          <h3 className="m-0 text-base font-semibold">Every run, per point ({LABELS[metric]}, {unit})</h3>
          <PointsStripChart columns={columns} unit={unit} />
          <p className="m-0 text-xs">Dots are individual runs; diamonds mark p50 and crosses mark p95 where there were enough samples. The statistics table above has the same numbers as text.</p>

          {isSweep ? (
            <>
              <h3 className="m-0 text-base font-semibold">Latency versus context length</h3>
              {rows.length >= 2 ? <ContextLatencyChart rows={rows} /> : <p className="m-0">A line chart needs at least two points.</p>}
              <div className="relative overflow-x-auto">
                <table aria-label="Latency by prompt length" className="w-full text-left text-sm">
                  <thead>
                    <tr>
                      {["Point", "Observed prompt tokens", "Median TTFT", "Median total"].map((h) => (
                        <th key={h} scope="col" className={th}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.label} className="border-t" style={{ borderColor: "var(--border)" }}>
                        <th scope="row" className={`${th} font-medium break-words`}>
                          {r.label}
                        </th>
                        <td className={th}>{r.observedTokens}</td>
                        <td className={th}>
                          <MetricValue metric={{ value: r.medianTtftMs, provenance: measured }} unit="ms" label="Median TTFT" />
                        </td>
                        <td className={th}>
                          <MetricValue metric={{ value: r.medianTotalMs, provenance: measured }} unit="ms" label="Median total" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}
          <p className="m-0 text-sm">{SIGNIFICANCE}</p>

          <div className="grid gap-2">
            {points.map((p) => (
              <details key={p.pointIndex}>
                <summary className="cursor-pointer break-words">Resources — {p.label}</summary>
                <ResourceSummaryView resources={p.benchmark.resources} provenance={measured} />
              </details>
            ))}
          </div>
        </>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {demo ? (
          <>
            <button type="button" disabled className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
              Download Markdown report
            </button>
            <button type="button" disabled className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
              Download HTML report
            </button>
          </>
        ) : (
          <>
            <DownloadButton label="Download Markdown report" getFile={() => getReport("md")} />
            <DownloadButton label="Download HTML report" getFile={() => getReport("html")} />
          </>
        )}
        <button ref={deleteRef} type="button" onClick={onDelete} disabled={!canDelete} className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Delete experiment
        </button>
      </div>
      <p className="m-0 text-xs">Reports are produced by the backend and state their methodology first. {SIGNIFICANCE}</p>
      {demo ? <p className="m-0 text-sm">Reports are produced by the backend and are not available in demo mode.</p> : null}
      {deleteReason ? <p className="m-0 text-sm">{deleteReason}</p> : null}
    </section>
  );
}
