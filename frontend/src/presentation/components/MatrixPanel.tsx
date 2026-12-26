import { useId, useRef, useState } from "react";
import { useCancelMatrix, useDeleteMatrix, useMatrix, useMatrixList, useStartMatrix } from "../../application/benchmark-queries";
import { useModelStatus } from "../../application/queries";
import { isMatrixActive, type MatrixResult, type MatrixVariant } from "../../domain/matrix";
import { agreementText, MATRIX_CAPTION, validateMatrixInput } from "../../domain/matrix-format";
import { formatNumber, formatPercent, verdictText } from "../../domain/regression-format";
import type { BenchmarkMetricKey } from "../../domain/benchmark";
import { ConfirmDialog } from "./ConfirmDialog";
import { ErrorAlert, toFailure } from "./ErrorAlert";

const REFERENCE = "float32";
const COLUMNS: { key: BenchmarkMetricKey; label: string }[] = [
  { key: "ttft_ms", label: "TTFT (ms)" },
  { key: "tpot_ms", label: "TPOT (ms)" },
  { key: "total_ms", label: "Total (ms)" },
  { key: "decode_tps", label: "Decode TPS" },
];

const judgement = (v: MatrixVariant, metric: BenchmarkMetricKey) => v.speed?.find((j) => j.metric === metric) ?? null;

function SpeedCell({ matrix, variant }: { matrix: MatrixResult; variant: MatrixVariant }) {
  if (variant.status !== "completed") {
    return (
      <span>
        {variant.status}
        {variant.errorCode ? ` (${variant.errorCode})` : ""}
      </span>
    );
  }
  if (variant.precision === REFERENCE) return <span>reference</span>;
  const total = judgement(variant, "total_ms");
  const perToken = judgement(variant, "tpot_ms");
  if (variant.lengthsDiffer) {
    return (
      <>
        <span>Not compared: output length differs</span>
        {perToken && perToken.verdict !== "insufficient_data" ? (
          <>
            <br />
            <span className="text-xs">Time per token: {verdictText(perToken.verdict)}</span>
          </>
        ) : null}
      </>
    );
  }
  if (!total) return <span>{isMatrixActive(matrix) ? "Judged when the matrix finishes" : "—"}</span>;
  return (
    <>
      <span className="font-semibold">{verdictText(total.verdict)}</span>
      <br />
      <span className="text-xs">
        {formatNumber(total.difference)} ({formatPercent(total.differencePercent)}){total.intervalLow === null ? "" : `, 95% interval ${formatNumber(total.intervalLow)} to ${formatNumber(total.intervalHigh)}`}
      </span>
    </>
  );
}

function Row({ matrix, variant }: { matrix: MatrixResult; variant: MatrixVariant }) {
  const isReference = variant.precision === REFERENCE;
  return (
    <tr className="border-t" style={{ borderColor: "var(--border)" }}>
      <th scope="row" className="px-2 py-1 font-medium">
        <span>{isReference ? `${variant.precision} (reference)` : variant.precision}</span>
        <br />
        <span className="text-xs">{variant.resolvedDtype ?? "—"}</span>
      </th>
      {COLUMNS.map(({ key }) => (
        <td key={key} className="px-2 py-1">
          {formatNumber(variant.medians?.[key] ?? null)}
        </td>
      ))}
      <td className="px-2 py-1">
        <SpeedCell matrix={matrix} variant={variant} />
      </td>
      <td className="px-2 py-1">
        {variant.agreement ? <span>{agreementText(variant.agreement)}</span> : <span>—</span>}
        {variant.deterministic === false ? (
          <>
            <br />
            <span className="text-xs">Output differed between runs; agreement is from the first run.</span>
          </>
        ) : null}
      </td>
    </tr>
  );
}

/** Benchmarks one prompt at several precisions against float32. All numbers come from the API. */
export function MatrixPanel({ disabledReason }: { disabledReason: string | null }) {
  const id = useId();
  const status = useModelStatus();
  const start = useStartMatrix();
  const cancel = useCancelMatrix();
  const remove = useDeleteMatrix();
  const list = useMatrixList();
  const [matrixId, setMatrixId] = useState<string | null>(null);
  const [prompt, setPrompt] = useState("");
  const [maxNewTokens, setMaxNewTokens] = useState("16");
  const [measuredRuns, setMeasuredRuns] = useState("5");
  const [warmupRuns, setWarmupRuns] = useState("1");
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const stored = list.data ?? [];
  // After a reload or a visit elsewhere, pick up the matrix that is still running.
  const running = stored.find(isMatrixActive);
  if (matrixId === null && running) setMatrixId(running.matrixId);
  const query = useMatrix(matrixId);
  const offered = (status.data?.engine?.precisions ?? []).filter((p) => p !== REFERENCE);
  const disabled = disabledReason !== null;
  const input = { prompt, maxNewTokens: Number(maxNewTokens), warmupRuns: Number(warmupRuns), measuredRuns: Number(measuredRuns), precisions: chosen };
  const problem = validateMatrixInput(input);
  const matrix: MatrixResult | null = matrixId === null ? null : query.data ?? (start.data?.matrixId === matrixId ? start.data : null);
  const active = isMatrixActive(matrix);
  // A matrix running while another one is on screen: it still blocks a new run.
  const elsewhere = running && running.matrixId !== matrixId ? running : null;
  const confirmDelete = () => {
    setConfirming(false);
    if (!matrix) return;
    remove.mutate(matrix.matrixId, {
      onSuccess: () => {
        setMatrixId(null);
        start.reset();
        headingRef.current?.focus(); // the Delete button is gone
      },
    });
  };
  const toggle = (name: string) => setChosen((c) => (c.includes(name) ? c.filter((n) => n !== name) : [...c, name]));

  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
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
          disabled={disabled || problem !== null || start.isPending || active || elsewhere !== null}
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
        {elsewhere ? (
          <button type="button" onClick={() => setMatrixId(elsewhere.matrixId)} className="rounded border px-3 py-1">
            Show running matrix
          </button>
        ) : null}
      </div>
      {!disabled && problem && (prompt !== "" || chosen.length > 0) ? <p className="m-0 text-sm">{problem}</p> : null}
      {stored.length > 0 ? (
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Earlier matrices
            <select value={matrixId ?? ""} onChange={(e) => setMatrixId(e.target.value || null)} disabled={disabled} className="rounded border px-2 py-1">
              <option value="">Choose a matrix</option>
              {stored.map((m) => (
                <option key={m.matrixId} value={m.matrixId}>
                  {`${m.createdAt.toLocaleString()} — ${m.status} — ${m.variants.map((v) => v.precision).join(", ")}`}
                </option>
              ))}
            </select>
          </label>
        </div>
      ) : null}
      {matrix && !active ? (
        <div>
          <button ref={deleteRef} type="button" disabled={remove.isPending} onClick={() => setConfirming(true)} className="rounded border px-3 py-1">
            Delete matrix
          </button>
        </div>
      ) : null}
      {confirming ? (
        <ConfirmDialog title="Delete this matrix?" description="Its agreement numbers cannot be recomputed. The benchmark records of its variants are kept." confirmLabel="Delete" onConfirm={confirmDelete} onCancel={() => setConfirming(false)} returnFocusTo={deleteRef} />
      ) : null}
      {remove.isError ? <ErrorAlert failure={toFailure(remove.error)} /> : null}
      {list.isError ? <ErrorAlert failure={toFailure(list.error)} /> : null}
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
