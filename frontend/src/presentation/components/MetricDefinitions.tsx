export function MetricDefinitions() {
  return (
    <section aria-labelledby="metric-definitions" className="mt-6 rounded border p-4" style={{ borderColor: "var(--border)" }}>
      <h2 id="metric-definitions" className="text-lg font-semibold">
        Metric definitions
      </h2>
      <dl className="mt-2 grid gap-2 text-sm">
        <div>
          <dt className="font-semibold">TTFT</dt>
          <dd>Time to first token: first output token time minus request start.</dd>
        </div>
        <div>
          <dt className="font-semibold">TPOT</dt>
          <dd>Time per output token after the first: (last − first token time) / (output tokens − 1). Needs at least 2 output tokens.</dd>
        </div>
        <div>
          <dt className="font-semibold">Decode TPS</dt>
          <dd>Decode tokens per second: (output tokens − 1) / (last − first token time). Needs at least 2 output tokens.</dd>
        </div>
        <div>
          <dt className="font-semibold">Total</dt>
          <dd>Request start until generation finished.</dd>
        </div>
      </dl>
      <p className="mt-2 text-sm" style={{ color: "var(--muted)" }}>
        Request start is taken once the adapter holds its lock. It includes tokenization and host-to-device transfer and excludes any
        waiting for the lock (queue wait). Values are adapter-observed, not client-observed.
      </p>
    </section>
  );
}
