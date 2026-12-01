import { useId } from "react";
import type { BenchmarkComparison } from "../../domain/benchmark";
import { deltaText, metricUnit } from "../../domain/benchmark-format";
import type { Provenance } from "../../domain/provenance";
import { MetricValue } from "./MetricValue";

const LABELS = { ttft_ms: "TTFT", tpot_ms: "TPOT", decode_tps: "Decode TPS", total_ms: "Total" } as const;

/** Means and deltas only. Comparability warnings come first and are never hidden. */
export function ComparisonView({ comparison, provenance }: { comparison: BenchmarkComparison; provenance: Provenance }) {
  const id = useId();
  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Comparison
      </h2>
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
        <p className="m-0 text-sm">No comparability warnings. These are means of a few runs, not a statistical test.</p>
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
                  {LABELS[m.metric]}
                </th>
                <td className="px-2 py-1">
                  {m.nA} / {m.nB}
                </td>
                <td className="px-2 py-1">
                  <MetricValue metric={{ value: m.meanA, provenance }} unit={metricUnit(m.metric)} label={`${LABELS[m.metric]} mean A`} />
                </td>
                <td className="px-2 py-1">
                  <MetricValue metric={{ value: m.meanB, provenance }} unit={metricUnit(m.metric)} label={`${LABELS[m.metric]} mean B`} />
                </td>
                <td className="px-2 py-1">{deltaText(m)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
