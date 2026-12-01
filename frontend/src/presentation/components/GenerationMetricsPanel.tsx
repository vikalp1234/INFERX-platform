import type { GenerationMetrics } from "../../domain/generation";
import { MetricValue } from "./MetricValue";

export function GenerationMetricsPanel({ metrics }: { metrics: GenerationMetrics }) {
  return (
    <section aria-labelledby="metrics-heading" className="grid grid-cols-1 gap-2">
      <h2 id="metrics-heading" className="text-lg font-semibold">
        Run metrics
      </h2>
      <dl className="m-0 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <dt className="font-medium">Time to first token (TTFT)</dt>
          <dd className="m-0">
            <MetricValue metric={metrics.ttft} unit="ms" label="TTFT" />
          </dd>
        </div>
        <div>
          <dt className="font-medium">Time per output token (TPOT)</dt>
          <dd className="m-0">
            <MetricValue metric={metrics.tpot} unit="ms" label="TPOT" needsTwoTokens />
          </dd>
        </div>
        <div>
          <dt className="font-medium">Decode tokens per second</dt>
          <dd className="m-0">
            <MetricValue metric={metrics.decodeTps} unit="tok/s" label="Decode TPS" needsTwoTokens />
          </dd>
        </div>
        <div>
          <dt className="font-medium">Total time</dt>
          <dd className="m-0">
            <MetricValue metric={metrics.total} unit="ms" label="Total" />
          </dd>
        </div>
        {metrics.kvCacheBytes ? (
          <div>
            <dt className="font-medium">KV-cache size (estimate)</dt>
            <dd className="m-0">
              <MetricValue metric={metrics.kvCacheBytes} unit="bytes" label="KV cache" />
            </dd>
          </div>
        ) : null}
      </dl>
    </section>
  );
}
