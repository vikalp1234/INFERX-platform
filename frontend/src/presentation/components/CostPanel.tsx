import { useId, useState } from "react";
import { useCostEstimate } from "../../application/benchmark-queries";
import { formatNumber, validateCostInput } from "../../domain/regression-format";
import { ErrorAlert, toFailure } from "./ErrorAlert";

/** A cost estimate from a price you enter. Always shown with its assumptions. */
export function CostPanel({ benchmarkId, disabledReason }: { benchmarkId: string; disabledReason: string | null }) {
  const id = useId();
  const cost = useCostEstimate();
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [problem, setProblem] = useState<string | null>(null);
  const result = cost.data?.benchmarkId === benchmarkId ? cost.data : undefined; // an estimate belongs to one record

  const run = () => {
    const message = validateCostInput(price, currency);
    setProblem(message);
    if (message === null) cost.mutate({ benchmarkId, hourlyPrice: Number(price), currency });
  };

  return (
    <section aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Cost estimate
      </h2>
      {disabledReason ? <p role="status">{disabledReason}</p> : null}
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm">
          Hourly price
          <input value={price} onChange={(e) => setPrice(e.target.value)} inputMode="decimal" disabled={disabledReason !== null} className="w-32 rounded border px-2 py-1" />
        </label>
        <label className="grid gap-1 text-sm">
          Currency
          <input value={currency} onChange={(e) => setCurrency(e.target.value)} maxLength={3} disabled={disabledReason !== null} className="w-20 rounded border px-2 py-1" />
        </label>
        <button type="button" onClick={run} disabled={disabledReason !== null || cost.isPending} className="rounded border px-3 py-1">
          Estimate cost
        </button>
      </div>
      {problem ? <p role="alert" className="m-0 text-sm">{problem}</p> : null}
      {cost.isError ? <ErrorAlert failure={toFailure(cost.error)} /> : null}
      {result ? (
        <div className="grid grid-cols-1 gap-2">
          <p className="m-0 font-semibold">Estimate, not a measurement</p>
          <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 text-sm">
            <dt>Per million output tokens</dt>
            <dd className="m-0">{result.costPerMillionOutputTokens === null ? "—" : `${formatNumber(result.costPerMillionOutputTokens, 4)} ${result.currency}`}</dd>
            <dt>Per request</dt>
            <dd className="m-0">{result.costPerRequest === null ? "—" : `${formatNumber(result.costPerRequest, 6)} ${result.currency}`}</dd>
            <dt>Observations used</dt>
            <dd className="m-0">{result.nObservations}</dd>
            <dt>Hourly price entered</dt>
            <dd className="m-0">
              {result.hourlyPrice} {result.currency}
            </dd>
          </dl>
          <ul aria-label="Assumptions" className="m-0 list-disc pl-6 text-sm">
            {result.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
          <p className="m-0 text-sm">Measured on: {Object.entries(result.environment).map(([k, v]) => `${k} ${v}`).join(", ") || "unknown"}.</p>
        </div>
      ) : null}
    </section>
  );
}
