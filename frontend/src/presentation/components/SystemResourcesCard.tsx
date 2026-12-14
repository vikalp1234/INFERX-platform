import { useSystemResources } from "../../application/queries";
import { RESOURCE_INTERPRETATION, cpuText, formatMb } from "../../domain/resources";
import { formatDateTime } from "../../domain/format";
import { ErrorAlert, toFailure } from "./ErrorAlert";
import { ResourceValue } from "./ResourceValue";

/** A point-in-time snapshot of the server machine. Fetched once and on Refresh, never polled. */
export function SystemResourcesCard() {
  const query = useSystemResources();
  const s = query.data;
  const provenance = s?.source === "demo" ? "demo" : "measured";
  return (
    <section aria-labelledby="system-resources-heading" className="rounded border p-4" style={{ borderColor: "var(--border)" }}>
      <h2 id="system-resources-heading" className="text-lg font-semibold">
        System resources
      </h2>
      {query.isPending ? <p role="status">Reading resources…</p> : null}
      {query.isError ? <ErrorAlert failure={toFailure(query.error)} /> : null}
      {s ? (
        <>
          <dl className="mt-2 grid gap-1 text-sm">
            <div>
              <dt className="inline font-semibold">Server process CPU: </dt>
              <dd className="inline">
                <ResourceValue label="Server process CPU" text={cpuText(s.processCpuPercent)} provenance={provenance} />
              </dd>
            </div>
            <div>
              <dt className="inline font-semibold">Server process memory: </dt>
              <dd className="inline">
                <ResourceValue label="Server process memory" text={formatMb(s.processRssMb)} provenance={provenance} />, {s.processThreads} threads
              </dd>
            </div>
            <div>
              <dt className="inline font-semibold">System CPU: </dt>
              <dd className="inline">
                <ResourceValue label="System CPU" text={`${s.systemCpuPercent.toFixed(1)} % of ${s.cpuCount} CPUs`} provenance={provenance} />
              </dd>
            </div>
            <div>
              <dt className="inline font-semibold">Available RAM: </dt>
              <dd className="inline">
                <ResourceValue label="Available RAM" text={`${formatMb(s.ramAvailableMb)} of ${formatMb(s.ramTotalMb)}`} provenance={provenance} />
              </dd>
            </div>
          </dl>
          <p className="mt-2 text-sm">GPU: {s.gpu}</p>
          <p className="m-0 text-xs">
            {s.note} Taken {formatDateTime(s.takenAt)}. {RESOURCE_INTERPRETATION}
          </p>
        </>
      ) : null}
      <button type="button" onClick={() => void query.refetch()} disabled={query.isFetching} className="mt-3 rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
        Refresh
      </button>
    </section>
  );
}
