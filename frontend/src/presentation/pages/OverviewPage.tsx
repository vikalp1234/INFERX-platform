import { useModelStatus, useRuns } from "../../application/queries";
import { formatDateTime } from "../../domain/format";
import type { RunSummary } from "../../domain/run";
import { RunMetricsChart } from "../charts/RunMetricsChart";
import { MetricDefinitions } from "../components/MetricDefinitions";
import { MetricValue } from "../components/MetricValue";
import { StateBadge } from "../components/StateBadge";
import { SystemResourcesCard } from "../components/SystemResourcesCard";

function StatusCard() {
  const status = useModelStatus();
  if (status.isPending) {
    return (
      <section aria-busy="true" aria-label="Model status" className="rounded border p-4" style={{ borderColor: "var(--border)" }}>
        Loading model status…
      </section>
    );
  }
  if (status.isError) {
    return (
      <section aria-label="Model status" className="rounded border p-4" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-semibold">Model</h2>
        <p role="status">Model status is unavailable.</p>
      </section>
    );
  }
  const s = status.data;
  return (
    <section aria-labelledby="model-heading" className="rounded border p-4" style={{ borderColor: "var(--border)" }}>
      <h2 id="model-heading" className="text-lg font-semibold">
        Model
      </h2>
      <p className="mt-2">
        <StateBadge state={s.state} /> <span className="ml-2">{s.loaded ? "Loaded" : "Not loaded"}</span>
      </p>
      <dl className="mt-2 grid gap-1 text-sm">
        <div>
          <dt className="inline font-semibold">Model ID: </dt>
          <dd className="inline break-all">{s.modelId}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Revision: </dt>
          <dd className="inline break-all">{s.revision}</dd>
        </div>
      </dl>
    </section>
  );
}

function RunRow({ run }: { run: RunSummary }) {
  return (
    <tr className="border-t" style={{ borderColor: "var(--border)" }}>
      <td className="px-2 py-1 whitespace-nowrap">{formatDateTime(run.createdAt)}</td>
      <td className="px-2 py-1">{run.kind}</td>
      <td className="px-2 py-1">{run.status}</td>
      <td className="px-2 py-1">{run.finishReason ?? "—"}</td>
      <td className="px-2 py-1">
        {run.promptTokens ?? "—"} / {run.outputTokens ?? "—"}
      </td>
      <td className="px-2 py-1">
        <MetricValue metric={run.ttft} unit="ms" label="TTFT" />
      </td>
      <td className="px-2 py-1">
        <MetricValue metric={run.tpot} unit="ms" label="TPOT" needsTwoTokens />
      </td>
      <td className="px-2 py-1">
        <MetricValue metric={run.decodeTps} unit="tok/s" label="Decode TPS" needsTwoTokens />
      </td>
      <td className="px-2 py-1">
        <MetricValue metric={run.total} unit="ms" label="Total" />
      </td>
    </tr>
  );
}

function RecentRuns() {
  const runs = useRuns({ limit: 10, offset: 0 });
  if (runs.isPending) {
    return (
      <section aria-busy="true" aria-label="Recent runs" className="mt-6">
        Loading runs…
      </section>
    );
  }
  if (runs.isError) {
    return (
      <section aria-label="Recent runs" className="mt-6">
        <p role="alert">Could not load runs. Try again shortly.</p>
      </section>
    );
  }
  const { items } = runs.data;
  if (items.length === 0) {
    return (
      <section aria-label="Recent runs" className="mt-6">
        <p>No runs yet — run a generation against the API.</p>
      </section>
    );
  }
  return (
    <section aria-label="Recent runs section" className="mt-6">
      <div className="relative overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="mb-2 text-left text-lg font-semibold">Recent runs</caption>
          <thead>
            <tr>
              {["Time", "Kind", "Status", "Finish", "Tokens in / out", "TTFT", "TPOT", "Decode TPS", "Total"].map((h) => (
                <th key={h} scope="col" className="px-2 py-1">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((run) => (
              <RunRow key={run.requestId} run={run} />
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4">
        <RunMetricsChart runs={items} />
      </div>
    </section>
  );
}

export function OverviewPage() {
  return (
    <>
      <h1 className="mb-4 text-2xl font-bold">Overview</h1>
      <div className="grid gap-4 lg:grid-cols-2">
        <StatusCard />
        <SystemResourcesCard />
      </div>
      <RecentRuns />
      <MetricDefinitions />
    </>
  );
}
