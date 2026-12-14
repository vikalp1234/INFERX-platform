import { useId } from "react";
import type { ResourceSummary } from "../../domain/benchmark";
import type { Provenance } from "../../domain/provenance";
import { RESOURCE_INTERPRETATION, cpuText, formatMb } from "../../domain/resources";
import { ResourceValue } from "./ResourceValue";

interface Props {
  resources: ResourceSummary | null;
  provenance: Provenance;
}

/** What the machine was doing during the measured runs. `null` means it was not captured. */
export function ResourceSummaryView({ resources, provenance }: Props) {
  const id = useId();
  const row = (label: string, text: string) => (
    <div key={label}>
      <dt className="inline font-semibold">{label}: </dt>
      <dd className="inline">
        <ResourceValue label={label} text={text} provenance={provenance} />
      </dd>
    </div>
  );
  return (
    <section aria-labelledby={`${id}-h`} className="grid gap-2">
      <h3 id={`${id}-h`} className="text-base font-semibold">
        Resources during the measured runs
      </h3>
      {resources === null ? (
        <p className="m-0 text-sm">Not captured by this protocol version (or resource sampling was off for this run).</p>
      ) : (
        <>
          <dl className="m-0 grid gap-1 text-sm">
            {row("Process CPU, mean", cpuText(resources.processCpuPercentMean))}
            {row("Process CPU, max", cpuText(resources.processCpuPercentMax))}
            {row("Process memory at start", formatMb(resources.processRssMbStart))}
            {row("Process memory, max", formatMb(resources.processRssMbMax))}
            {row("Process memory at end", formatMb(resources.processRssMbEnd))}
            {row("System CPU, mean", resources.systemCpuPercentMean === null ? "n/a" : `${resources.systemCpuPercentMean.toFixed(1)} %`)}
            {row("Lowest available RAM", `${formatMb(resources.systemRamAvailableMbMin)} of ${formatMb(resources.systemRamTotalMb)}`)}
            <div>
              <dt className="inline font-semibold">CPUs: </dt>
              <dd className="inline">{resources.cpuCount}</dd>
            </div>
          </dl>
          <p className="m-0 text-sm">
            {resources.samples} samples every {resources.intervalMs} ms. GPU: {resources.gpu}.
          </p>
          {resources.error ? <p className="m-0 text-sm">Sampling stopped early: {resources.error}. Values cover the samples gathered before that.</p> : null}
        </>
      )}
      <p className="m-0 text-xs">{RESOURCE_INTERPRETATION}</p>
    </section>
  );
}
