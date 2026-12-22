import { useId, useState } from "react";
import { useCancelMatrix, useMatrix, useStartMatrix } from "../../application/benchmark-queries";
import { useModelStatus } from "../../application/queries";
import { isMatrixActive, type MatrixResult, type MatrixVariant } from "../../domain/matrix";
import { agreementText, MATRIX_CAPTION, validateMatrixInput } from "../../domain/matrix-format";
import { formatNumber, formatPercent, verdictText } from "../../domain/regression-format";
import type { BenchmarkMetricKey } from "../../domain/benchmark";
import { ErrorAlert, toFailure } from "./ErrorAlert";

const REFERENCE = "float32";
const COLUMNS: { key: BenchmarkMetricKey; label: string }[] = [
  { key: "ttft_ms", label: "TTFT (ms)" },
  { key: "tpot_ms", label: "TPOT (ms)" },
  { key: "total_ms", label: "Total (ms)" },
  { key: "decode_tps", label: "Decode TPS" },
];

const judgement = (v: MatrixVariant, metric: BenchmarkMetricKey) => v.speed?.find((j) => j.metric === metric) ?? null;

/** The reference's median for a metric is the baseline side of any variant's verdict. */
function referenceMedian(matrix: MatrixResult, metric: BenchmarkMetricKey): number | null {
  for (const v of matrix.variants) {
    const j = judgement(v, metric);
    if (j) return j.medianBaseline;
  }
  return null;
}

function Row({ matrix, variant }: { matrix: MatrixResult; variant: MatrixVariant }) {
  const isReference = variant.precision === REFERENCE;
  const total = judgement(variant, "total_ms");
  return (
    <tr className="border-t" style={{ borderColor: "var(--border)" }}>
      <th scope="row" className="px-2 py-1 font-medium">
        <span>{isReference ? `${variant.precision} (reference)` : variant.precision}</span>
        <br />
        <span className="text-xs">{variant.resolvedDtype ?? "—"}</span>
      </th>
      {COLUMNS.map(({ key }) => {
        const j = judgement(variant, key);
        const value = isReference ? referenceMedian(matrix, key) : (j?.medianCandidate ?? null);
        return (
          <td key={key} className="px-2 py-1">
            {formatNumber(value)}
          </td>
        );
      })}
      <td className="px-2 py-1">
        {variant.status !== "completed" ? (
          <span>
            {variant.status}
            {variant.errorCode ? ` (${variant.errorCode})` : ""}
          </span>
        ) : isReference ? (
          <span>reference</span>
        ) : total ? (
          <>
            <span className="font-semibold">{verdictText(total.verdict)}</span>
            <br />
            <span className="text-xs">
              {formatNumber(total.difference)} ({formatPercent(total.differencePercent)}){total.intervalLow === null ? "" : `, 95% interval ${formatNumber(total.intervalLow)} to ${formatNumber(total.intervalHigh)}`}
            </span>
          </>
        ) : (
          <span>—</span>
        )}
      </td>
      <td className="px-2 py-1">{variant.agreement ? <span>{agreementText(variant.agreement)}</span> : <span>—</span>}</td>
    </tr>
  );
}

/** Benchmarks one prompt at several precisions against float32. All numbers come from the API. */
export function MatrixPanel({ disabledReason }: { disabledReason: string | null }) {
  const id = useId();
  const status = useModelStatus();
  const start = useStartMatrix();
  const cancel = useCancelMatrix();
  const [matrixId, setMatrixId] = useState<string | null>(null);
  const [prompt, setPrompt] = useState("");
  const [maxNewTokens, setMaxNewTokens] = useState("16");
  const [measuredRuns, setMeasuredRuns] = useState("5");
  const [warmupRuns, setWarmupRuns] = useState("1");
  const [chosen, setChosen] = useState<string[]>([]);
  const query = useMatrix(matrixId);
  const offered = (status.data?.engine?.precisions ?? []).filter((p) => p !== REFERENCE);
  const disabled = disabledReason !== null;
  const input = { prompt, maxNewTokens: Number(maxNewTokens), warmupRuns: Number(warmupRuns), measuredRuns: Number(measuredRuns), precisions: chosen };
  const problem = validateMatrixInput(input);
  const matrix: MatrixResult | null = matrixId === null ? null : query.data ?? (start.data?.matrixId === matrixId ? start.data : null);
  const active = isMatrixActive(matrix);
  const toggle = (name: string) => setChosen((c) => (c.includes(name) ? c.filter((n) => n !== name) : [...c, name]));

  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Precision matrix
      </h2>
      {disabledReason ? <p role="status">{disabledReason}</p> : null}
      <p className="m-0 text-sm">float32 is always run first as the reference. Each chosen precision is then benchmarked on the same prompt, one after another (this can take minutes).</p>
      <label className="grid gap-1 text-sm">
        Matrix prompt
        <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} disabled={disabled} rows={2} className="rounded border px-2 py-1" />
      </label>
      <fieldset className="flex flex-wrap gap-4 border-0 p-0" disabled={disabled}>
        <legend className="text-sm">Precisions</legend>
        {offered.map((name) => (
          <label key={name} className="flex items-center gap-1 text-sm">
            <input type="checkbox" checked={chosen.includes(name)} onChange={() => toggle(name)} />
            {name}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm">
          Matrix new tokens
          <input value={maxNewTokens} onChange={(e) => setMaxNewTokens(e.target.value)} inputMode="numeric" disabled={disabled} className="w-24 rounded border px-2 py-1" />
        </label>
        <label className="grid gap-1 text-sm">
          Matrix measured runs
          <input value={measuredRuns} onChange={(e) => setMeasuredRuns(e.target.value)} inputMode="numeric" disabled={disabled} className="w-24 rounded border px-2 py-1" />
        </label>
        <label className="grid gap-1 text-sm">
          Matrix warm-up runs
          <input value={warmupRuns} onChange={(e) => setWarmupRuns(e.target.value)} inputMode="numeric" disabled={disabled} className="w-24 rounded border px-2 py-1" />
        </label>
        <button
          type="button"
          disabled={disabled || problem !== null || start.isPending || active}
          onClick={() => start.mutate(input, { onSuccess: (m) => setMatrixId(m.matrixId) })}
          className="rounded border px-3 py-1"
        >
          Run matrix
        </button>
        {active && matrix ? (
          <button type="button" disabled={cancel.isPending} onClick={() => cancel.mutate(matrix.matrixId)} className="rounded border px-3 py-1">
            Cancel matrix
          </button>
        ) : null}
      </div>
      {!disabled && problem && (prompt !== "" || chosen.length > 0) ? <p className="m-0 text-sm">{problem}</p> : null}
      {start.isError ? <ErrorAlert failure={toFailure(start.error)} /> : null}
      {query.isError ? <ErrorAlert failure={toFailure(query.error)} /> : null}
      {cancel.isError ? <ErrorAlert failure={toFailure(cancel.error)} /> : null}
      {matrix ? (
        <div className="grid grid-cols-1 gap-2">
          <p className="m-0 text-sm">
            Matrix status: {matrix.status}
            {matrix.errorCode ? ` (${matrix.errorCode})` : ""}
          </p>
          <div className="relative overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Precision matrix results</caption>
              <thead>
                <tr>
                  {["Precision", ...COLUMNS.map((c) => c.label), "Total time vs float32", "Output agreement"].map((h) => (
                    <th key={h} scope="col" className="px-2 py-1">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matrix.variants.map((v) => (
                  <Row key={v.precision} matrix={matrix} variant={v} />
                ))}
              </tbody>
            </table>
          </div>
          <p className="m-0 text-sm">{MATRIX_CAPTION}</p>
        </div>
      ) : null}
    </section>
  );
}
