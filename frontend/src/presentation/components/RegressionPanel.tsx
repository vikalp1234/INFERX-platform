import { useId, useState } from "react";
import { useBaselines, useRegressionCheck, useSaveBaseline } from "../../application/benchmark-queries";
import { BASELINE_NAME, formatNumber, formatPercent, validateTolerance, verdictText } from "../../domain/regression-format";
import { ErrorAlert, toFailure } from "./ErrorAlert";

const LABELS = { ttft_ms: "TTFT (ms)", tpot_ms: "TPOT (ms)", decode_tps: "Decode TPS", total_ms: "Total (ms)" } as const;

/** Checks the selected record against a named baseline. All statistics come from the API. */
export function RegressionPanel({ benchmarkId, disabledReason }: { benchmarkId: string; disabledReason: string | null }) {
  const id = useId();
  const baselines = useBaselines();
  const save = useSaveBaseline();
  const check = useRegressionCheck();
  const [picked, setPicked] = useState("");
  const [tolerance, setTolerance] = useState("5");
  const [name, setName] = useState("");
  const names = baselines.data ?? [];
  const toleranceError = validateTolerance(tolerance);
  const nameError = name !== "" && !BASELINE_NAME.test(name) ? "Use letters, digits, dot, dash or underscore, starting with a letter or digit (up to 64)." : null;
  const result = check.data?.candidateId === benchmarkId ? check.data : undefined; // a verdict belongs to one record

  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Regression check
      </h2>
      {disabledReason ? <p role="status">{disabledReason}</p> : null}
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm">
          Baseline
          <select value={picked} onChange={(e) => setPicked(e.target.value)} disabled={disabledReason !== null} className="rounded border px-2 py-1">
            <option value="">Choose a baseline</option>
            {names.map((b) => (
              <option key={b.name} value={b.name}>
                {b.name}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-sm">
          Tolerance (%)
          <input value={tolerance} onChange={(e) => setTolerance(e.target.value)} inputMode="decimal" disabled={disabledReason !== null} className="w-24 rounded border px-2 py-1" aria-invalid={toleranceError !== null} />
        </label>
        <button
          type="button"
          disabled={disabledReason !== null || picked === "" || toleranceError !== null || check.isPending}
          onClick={() => check.mutate({ baseline: picked, candidate: benchmarkId, tolerancePercent: Number(tolerance) })}
          className="rounded border px-3 py-1"
        >
          Check against baseline
        </button>
      </div>
      {toleranceError ? <p role="alert" className="m-0 text-sm">{toleranceError}</p> : null}
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm">
          Baseline name
          <input value={name} onChange={(e) => setName(e.target.value)} disabled={disabledReason !== null} className="rounded border px-2 py-1" aria-invalid={nameError !== null} />
        </label>
        <button
          type="button"
          disabled={disabledReason !== null || name === "" || nameError !== null || save.isPending}
          onClick={() => save.mutate({ name, benchmarkId }, { onSuccess: () => setPicked(name) })}
          className="rounded border px-3 py-1"
        >
          Save this record as baseline
        </button>
      </div>
      {nameError ? <p role="alert" className="m-0 text-sm">{nameError}</p> : null}
      {save.isSuccess ? <p role="status">Saved baseline “{save.data.name}”.</p> : null}
      {save.isError ? <ErrorAlert failure={toFailure(save.error)} /> : null}
      {baselines.isError ? <ErrorAlert failure={toFailure(baselines.error)} /> : null}
      {check.isError ? <ErrorAlert failure={toFailure(check.error)} /> : null}
      {result ? (
        <div className="grid grid-cols-1 gap-3">
          {!result.comparable ? (
            <div role="alert" className="rounded p-3" style={{ background: "var(--warn-bg)", color: "var(--warn-fg)" }}>
              <p className="m-0 font-semibold">These records cannot be compared</p>
              <ul aria-label="Reasons" className="m-0 list-disc pl-6">
                {result.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {result.warnings.length > 0 ? (
            <ul aria-label="Comparability warnings" className="m-0 list-disc pl-6 text-sm">
              {result.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}
          {result.metrics.length > 0 ? (
            <div className="relative overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="sr-only">Regression verdict per metric</caption>
                <thead>
                  <tr>
                    {["Metric", "n (baseline / candidate)", "Median baseline", "Median candidate", "Difference", "95% interval", "Verdict"].map((h) => (
                      <th key={h} scope="col" className="px-2 py-1">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.metrics.map((m) => (
                    <tr key={m.metric} className="border-t" style={{ borderColor: "var(--border)" }}>
                      <th scope="row" className="px-2 py-1 font-medium">
                        {LABELS[m.metric]}
                      </th>
                      <td className="px-2 py-1">
                        {m.nBaseline} / {m.nCandidate}
                      </td>
                      <td className="px-2 py-1">{formatNumber(m.medianBaseline)}</td>
                      <td className="px-2 py-1">{formatNumber(m.medianCandidate)}</td>
                      <td className="px-2 py-1">
                        {formatNumber(m.difference)} ({formatPercent(m.differencePercent)})
                      </td>
                      <td className="px-2 py-1">
                        {m.intervalLow === null ? "—" : `${formatNumber(m.intervalLow)} to ${formatNumber(m.intervalHigh)}`}
                      </td>
                      <td className="px-2 py-1 font-semibold">{verdictText(m.verdict)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <p className="m-0 text-sm">
            Method: {result.method}; {Math.round(result.confidence * 100)}% interval, {result.resamples} resamples; tolerance {result.tolerancePercent}%. A verdict describes these two samples, not the cause of a difference.
          </p>
        </div>
      ) : null}
    </section>
  );
}
