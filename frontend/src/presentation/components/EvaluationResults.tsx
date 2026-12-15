import { useId } from "react";
import { type EvaluationComparison, type EvaluationRecord, evaluationDeltaText, evaluationMeanText, formatEvalPercentiles, scoreText } from "../../domain/evaluation";
import type { ExportedFile } from "../../domain/benchmark";
import { formatDateTime } from "../../domain/format";
import { DownloadButton } from "./DownloadButton";
import { MetricValue } from "./MetricValue";

const METRIC_LABELS: Record<string, string> = { score: "Score", pass_rate: "Pass rate", ttft_ms: "TTFT", total_ms: "Total time" };

export function EvaluationResults({ record, exportFile }: { record: EvaluationRecord; exportFile: (format: "json" | "md") => Promise<ExportedFile> }) {
  const id = useId();
  const s = record.summary;
  const provenance = record.environment["source"] === "demo" ? "demo" : "measured";
  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Evaluation results
      </h2>
      {!s.complete ? (
        <p role="status" className="m-0 rounded p-3" style={{ background: "var(--warn-bg)", color: "var(--warn-fg)" }}>
          Incomplete ({record.status}): {s.nNotRun} item(s) did not run. This record cannot be compared.
        </p>
      ) : null}
      <dl className="m-0 grid grid-cols-1 gap-1 text-sm md:grid-cols-2">
        <div>
          <dt className="inline font-medium">Time: </dt>
          <dd className="inline">{formatDateTime(record.createdAt)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Model: </dt>
          <dd className="inline break-all">
            {record.modelId} @ {record.revision}
          </dd>
        </div>
        <div>
          <dt className="inline font-medium">Evaluator: </dt>
          <dd className="inline">
            {record.evaluatorName} v{record.evaluatorVersion}
          </dd>
        </div>
        <div>
          <dt className="inline font-medium">Protocol: </dt>
          <dd className="inline">{record.protocolVersion}</dd>
        </div>
      </dl>
      <div>
        <p className="m-0 text-lg font-semibold">
          Mean score: <span data-testid="score-mean">{scoreText(s.scoreMean)}</span>
        </p>
        <p className="m-0 text-sm">Pass rate: {s.passRate === null ? "—" : `${(s.passRate * 100).toFixed(1)}%`}</p>
        <p className="m-0 text-sm">
          Scored {s.nScored} of {s.nItems} items · {s.nFailed} failed · {s.nNotRun} not run
        </p>
        <p className="m-0 text-sm">
          TTFT mean <MetricValue metric={{ value: s.ttftMsMean, provenance }} unit="ms" label="TTFT mean" /> · total mean <MetricValue metric={{ value: s.totalMsMean, provenance }} unit="ms" label="Total mean" />
        </p>
        <p className="m-0 text-sm">TTFT: {formatEvalPercentiles(s.ttftMs, "ms")}</p>
        <p className="m-0 text-sm">Total: {formatEvalPercentiles(s.totalMs, "ms")}</p>
      </div>
      <div>
        <h3 className="m-0 text-base font-semibold">Dataset</h3>
        <p className="m-0 text-sm">
          {record.dataset.name} · {record.dataset.itemCount} items · source: {record.dataset.source} · licence: {record.dataset.licence}
        </p>
        <p className="m-0 text-sm">
          SHA-256: <code className="break-all">{record.dataset.sha256}</code>
        </p>
        <p className="m-0 text-xs">Name, source and licence are as stated by the supplier; INFERX has not verified them.</p>
      </div>
      <div className="relative overflow-x-auto">
        <table aria-label="Per-item results" className="w-full text-left text-sm">
          <thead>
            <tr>
              {["Item", "Status", "Score", "Failure", "Output tokens", "TTFT (ms)", "Total (ms)", "Output hash"].map((h) => (
                <th key={h} scope="col" className="px-2 py-1">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {record.items.map((i) => (
              <tr key={i.index} className="border-t" style={{ borderColor: "var(--border)" }}>
                <td className="px-2 py-1">{i.index + 1}</td>
                <td className="px-2 py-1">{i.status}</td>
                <td className="px-2 py-1">{i.score === null ? "—" : i.score.toFixed(2)}</td>
                <td className="px-2 py-1">{i.failureCode ?? "—"}</td>
                <td className="px-2 py-1">{i.outputTokens ?? "—"}</td>
                <td className="px-2 py-1">{i.ttftMs === null ? "—" : i.ttftMs.toFixed(1)}</td>
                <td className="px-2 py-1">{i.totalMs === null ? "—" : i.totalMs.toFixed(1)}</td>
                <td className="px-2 py-1 font-mono">{i.outputSha256 === null ? "—" : i.outputSha256.slice(0, 12)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {record.limitations.length > 0 ? (
        <ul aria-label="Limitations" className="m-0 list-disc pl-6 text-sm">
          {record.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap gap-3">
        <DownloadButton label="Download JSON" getFile={() => exportFile("json")} />
        <DownloadButton label="Download Markdown" getFile={() => exportFile("md")} />
      </div>
    </section>
  );
}

export function EvaluationComparisonView({ comparison }: { comparison: EvaluationComparison }) {
  const id = useId();
  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h3 id={`${id}-h`} className="text-lg font-semibold">
        Comparison
      </h3>
      {comparison.warnings.length > 0 ? (
        <div role="alert" className="rounded p-3" style={{ background: "var(--warn-bg)", color: "var(--warn-fg)" }}>
          <p className="m-0 font-semibold">Read before comparing</p>
          <ul aria-label="Comparability warnings" className="m-0 list-disc pl-6">
            {comparison.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="m-0 text-sm">No comparability warnings. These are means over scored items, not a statistical test.</p>
      )}
      <div className="relative overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Mean per metric for A and B, and B minus A</caption>
          <thead>
            <tr>
              {["Metric", "n (A / B)", "Mean A", "Mean B", "B minus A"].map((h) => (
                <th key={h} scope="col" className="px-2 py-1">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {comparison.metrics.map((m) => (
              <tr key={m.metric} className="border-t" style={{ borderColor: "var(--border)" }}>
                <th scope="row" className="px-2 py-1 font-medium">
                  {METRIC_LABELS[m.metric] ?? m.metric}
                </th>
                <td className="px-2 py-1">
                  {m.nA} / {m.nB}
                </td>
                <td className="px-2 py-1">{evaluationMeanText(m, m.meanA)}</td>
                <td className="px-2 py-1">{evaluationMeanText(m, m.meanB)}</td>
                <td className="px-2 py-1">{evaluationDeltaText(m)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
