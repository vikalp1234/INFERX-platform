import { type RefObject, useId } from "react";
import { BENCHMARK_METRICS, type BenchmarkMetricKey, type BenchmarkRecord, type ExportedFile } from "../../domain/benchmark";
import { formatPercentiles, formatSummary, metricUnit } from "../../domain/benchmark-format";
import { formatDateTime } from "../../domain/format";
import { PERCENTILE_METHOD } from "../../domain/statistics";
import type { Provenance } from "../../domain/provenance";
import { DownloadButton } from "./DownloadButton";
import { MetricValue } from "./MetricValue";
import { ObservationsChart } from "./ObservationsChart";
import { ProvenanceBadge } from "./ProvenanceBadge";
import { ResourceSummaryView } from "./ResourceSummaryView";

const LABELS: Record<BenchmarkMetricKey, string> = { ttft_ms: "TTFT", tpot_ms: "TPOT", decode_tps: "Decode TPS", total_ms: "Total" };

interface Props {
  record: BenchmarkRecord;
  exportFile: (format: "csv" | "json") => Promise<ExportedFile>;
  canDelete: boolean;
  deleteReason: string | null;
  onDelete: () => void;
  deleteRef: RefObject<HTMLButtonElement | null>;
}

function Pairs({ data }: { data: Record<string, unknown> }) {
  return (
    <dl className="m-0 grid gap-1 text-sm">
      {Object.entries(data).map(([k, v]) => (
        <div key={k}>
          <dt className="inline font-semibold">{k}: </dt>
          <dd className="inline break-all">{typeof v === "string" ? v : JSON.stringify(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function BenchmarkDetail({ record, exportFile, canDelete, deleteReason, onDelete, deleteRef }: Props) {
  const id = useId();
  const provenance: Provenance = record.source === "demo" ? "demo" : "measured";
  const cell = (value: number | null) => ({ value, provenance });
  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-4">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Benchmark details
      </h2>
      <p className="m-0">
        <strong>{record.label ?? record.benchmarkId}</strong> — {formatDateTime(record.createdAt)} — status: {record.status}
        {record.errorCode ? ` (${record.errorCode})` : ""} <ProvenanceBadge provenance={provenance} />
      </p>
      <p className="m-0 text-sm">
        Model {record.modelId} @ {record.revision}; {record.promptTokens} prompt tokens; {record.warmupRuns} warm-up run(s) discarded; {record.observations.length} of {record.measuredRuns} measured run(s) recorded.
      </p>
      <p className="m-0 text-sm">Protocol: {record.protocolVersion ?? "legacy basic benchmark (no protocol version)"}</p>
      <p className="m-0 text-sm break-all">
        Prompt identity: {record.promptSha256 ? <>SHA-256 <code>{record.promptSha256}</code> ({record.promptChars ?? "?"} characters)</> : "not recorded"}
      </p>
      <Pairs data={record.config} />
      <Pairs data={record.environment} />
      <div>
        <h3 className="text-base font-semibold">Summaries</h3>
        <table aria-label="Summaries" className="w-full text-left text-sm">
          <tbody>
            {BENCHMARK_METRICS.map((key) => (
              <tr key={key} className="border-t" style={{ borderColor: "var(--border)" }}>
                <th scope="row" className="px-2 py-1 font-medium">
                  {LABELS[key]}
                </th>
                <td className="px-2 py-1">
                  <div>
                    {formatSummary(record.summaries[key], metricUnit(key))} <ProvenanceBadge provenance={provenance} />
                  </div>
                  <div>
                    {formatPercentiles(record.summaries[key], metricUnit(key))} <ProvenanceBadge provenance={provenance} />
                  </div>
                  <div className="text-xs">
                    Outliers (1.5×IQR, not removed): {record.summaries[key].outliers === null ? "n/a (needs ≥ 8 samples)" : record.summaries[key].outliers}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="m-0 text-xs">
        Percentiles: {record.percentileMethod || PERCENTILE_METHOD}; shown only with enough samples (p50 ≥ 5, p95 ≥ 20, p99 ≥ 100). Raw observations are kept; nothing is removed.
      </p>
      <ResourceSummaryView resources={record.resources} provenance={provenance} />
      <ObservationsChart observations={record.observations} />
      <div className="relative overflow-x-auto">
        <table aria-label="Observations" className="w-full text-left text-sm">
          <thead>
            <tr>
              {["Run", "Output tokens", "TTFT", "TPOT", "Decode TPS", "Total"].map((h) => (
                <th key={h} scope="col" className="px-2 py-1">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {record.observations.map((o) => (
              <tr key={o.index} className="border-t" style={{ borderColor: "var(--border)" }}>
                <td className="px-2 py-1">{o.index + 1}</td>
                <td className="px-2 py-1">{o.outputTokens}</td>
                <td className="px-2 py-1">
                  <MetricValue metric={cell(o.ttftMs)} unit="ms" label="TTFT" />
                </td>
                <td className="px-2 py-1">
                  <MetricValue metric={cell(o.tpotMs)} unit="ms" label="TPOT" needsTwoTokens />
                </td>
                <td className="px-2 py-1">
                  <MetricValue metric={cell(o.decodeTps)} unit="tok/s" label="Decode TPS" needsTwoTokens />
                </td>
                <td className="px-2 py-1">
                  <MetricValue metric={cell(o.totalMs)} unit="ms" label="Total" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <h3 className="text-base font-semibold">Limitations</h3>
        <ul aria-label="Limitations" className="m-0 list-disc pl-6 text-sm">
          {record.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </div>
      <div className="flex flex-wrap gap-3">
        <DownloadButton label="Export CSV" getFile={() => exportFile("csv")} />
        <DownloadButton label="Export JSON" getFile={() => exportFile("json")} />
        <button ref={deleteRef} type="button" onClick={onDelete} disabled={!canDelete} className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Delete benchmark
        </button>
      </div>
      {deleteReason ? <p className="m-0 text-sm">{deleteReason}</p> : null}
    </section>
  );
}
