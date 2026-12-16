import { useId } from "react";
import { formatDateTime } from "../../domain/format";
import { type FailureEventPage, type HistogramSeries, type ObservabilitySummary, counterTotal, errorCodeBreakdown, errorRate, quantileText, statusBreakdown } from "../../domain/observability";

const BORDER = { borderColor: "var(--border)" } as const;
const TH = "px-2 py-1";

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="grid grid-cols-1 gap-2 rounded border p-4" style={BORDER}>
      <h2 id={id} className="text-lg font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

const gauge = (s: ObservabilitySummary, name: string): number => s.gauges.find((g) => g.name === name)?.value ?? 0;

export function RightNowPanel({ summary, modelState }: { summary: ObservabilitySummary | undefined; modelState: string | null }) {
  return (
    <Panel title="Right now">
      <dl className="m-0 grid gap-1 text-sm">
        <div>
          <dt className="inline font-semibold">Waiting in queue: </dt>
          <dd className="inline">{summary ? gauge(summary, "queue_waiting") : "—"}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Running: </dt>
          <dd className="inline">{summary ? gauge(summary, "queue_running") : "—"}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Model state: </dt>
          <dd className="inline">{modelState ?? "—"}</dd>
        </div>
      </dl>
    </Panel>
  );
}

export function RequestsPanel({ summary }: { summary: ObservabilitySummary }) {
  const { errors, total, rate } = errorRate(summary);
  const rejected = counterTotal(summary, "requests_rejected_total");
  return (
    <Panel title="Requests">
      {total === 0 ? <p className="m-0">No requests recorded yet</p> : null}
      <dl className="m-0 grid gap-1 text-sm">
        <div>
          <dt className="inline font-semibold">Total requests: </dt>
          <dd className="inline">{total}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Error rate: </dt>
          <dd className="inline">{rate === null ? "n/a (no requests yet)" : `${(rate * 100).toFixed(1)} % (${errors} of ${total})`}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Rejected for capacity: </dt>
          <dd className="inline">{rejected}</dd>
        </div>
      </dl>
      <div className="relative overflow-x-auto">
        <table aria-label="Requests by status class" className="text-left text-sm">
          <thead>
            <tr>
              <th scope="col" className={TH}>
                Status class
              </th>
              <th scope="col" className={TH}>
                Requests
              </th>
            </tr>
          </thead>
          <tbody>
            {statusBreakdown(summary).map((row) => (
              <tr key={row.statusClass}>
                <th scope="row" className={`${TH} font-normal`}>
                  {row.statusClass}
                </th>
                <td className={TH}>{row.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="m-0 text-xs">4xx and 5xx count as errors. "aborted" means the client went away before the response finished; it is not counted as an error.</p>
    </Panel>
  );
}

export function ErrorCodesPanel({ summary }: { summary: ObservabilitySummary }) {
  const rows = errorCodeBreakdown(summary);
  return (
    <Panel title="Errors by code">
      {rows.length === 0 ? (
        <p className="m-0">No failed inferences recorded.</p>
      ) : (
        <div className="relative overflow-x-auto">
          <table aria-label="Failed inferences by error code" className="text-left text-sm">
            <thead>
              <tr>
                <th scope="col" className={TH}>
                  Error code
                </th>
                <th scope="col" className={TH}>
                  Count
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.code}>
                  <th scope="row" className={`${TH} font-normal`}>
                    {r.code}
                  </th>
                  <td className={TH}>{r.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

const TITLES: Record<string, [string, string]> = {
  http_request_duration_ms: ["HTTP request duration", "ms"],
  queue_wait_ms: ["Wait for a free slot", "ms"],
  ttft_ms: ["Time to first token", "ms"],
  total_ms: ["Total time", "ms"],
  output_tokens: ["Output tokens", "tokens"],
  model_load_ms: ["Model load", "ms"],
  model_unload_ms: ["Model unload", "ms"],
};

const labelText = (h: HistogramSeries): string => {
  const values = Object.values(h.labels);
  return values.length ? ` (${values.join(", ")})` : "";
};

function LatencyTable({ label, rows }: { label: string; rows: HistogramSeries[] }) {
  return (
    <div className="relative overflow-x-auto">
      <table aria-label={label} className="w-full text-left text-sm">
        <thead>
          <tr>
            {["Metric", "Count", "p50", "p95", "p99"].map((h) => (
              <th key={h} scope="col" className={TH}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((h) => {
            const [title, unit] = TITLES[h.name] ?? [h.name, ""];
            const name = `${title}${labelText(h)}`;
            return (
              <tr key={`${h.name}-${JSON.stringify(h.labels)}`} aria-label={name}>
                <th scope="row" className={`${TH} font-normal`}>
                  {name}
                </th>
                <td className={TH}>{h.count}</td>
                <td className={TH}>{quantileText(h.p50, unit)}</td>
                <td className={TH}>{quantileText(h.p95, unit)}</td>
                <td className={TH}>{quantileText(h.p99, unit)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const METHOD_NOTE =
  "Each figure is the upper bound of the histogram bucket that holds that quantile (an upper estimate, not an exact value), shown only once there are enough samples (5 for p50, 20 for p95, 100 for p99). Counts are since the server started.";

export function LatencyPanel({ summary }: { summary: ObservabilitySummary }) {
  const rows = summary.histograms.filter((h) => h.name in TITLES && h.name !== "model_load_ms" && h.name !== "model_unload_ms");
  return (
    <Panel title="Latency and waiting">
      {rows.length === 0 ? <p className="m-0">No latency data yet.</p> : <LatencyTable label="Latency and waiting" rows={rows} />}
      <p className="m-0 text-xs">{METHOD_NOTE}</p>
    </Panel>
  );
}

export function ModelOpsPanel({ summary }: { summary: ObservabilitySummary }) {
  const rows = summary.histograms.filter((h) => h.name === "model_load_ms" || h.name === "model_unload_ms");
  const failed = counterTotal(summary, "model_op_failures_total", { outcome: "failed" });
  const timedOut = counterTotal(summary, "model_op_failures_total", { outcome: "timeout" });
  return (
    <Panel title="Model load and unload">
      {rows.length === 0 ? <p className="m-0">No model loads or unloads recorded yet.</p> : <LatencyTable label="Model load and unload" rows={rows} />}
      <p className="m-0 text-sm">
        Failed operations: {failed}; timed out: {timedOut}.
      </p>
    </Panel>
  );
}

export function RecentFailuresPanel({ page }: { page: FailureEventPage | undefined }) {
  const items = page?.items ?? [];
  return (
    <Panel title="Recent failures">
      {page && items.length === 0 ? <p className="m-0">No failures recorded yet.</p> : null}
      {items.length > 0 ? (
        <div className="relative overflow-x-auto">
          <table aria-label="Recent failures" className="w-full text-left text-sm">
            <thead>
              <tr>
                {["Time", "Request ID", "Request", "Status", "Error code", "Duration"].map((h) => (
                  <th key={h} scope="col" className={TH}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <tr key={`${e.requestId}-${e.time.getTime()}`}>
                  <td className={TH}>{formatDateTime(e.time)}</td>
                  <td className={TH}>
                    <code>{e.requestId}</code>
                  </td>
                  <td className={TH}>
                    {e.method} {e.route}
                  </td>
                  <td className={TH}>{e.status}</td>
                  <td className={TH}>{e.errorCode ?? "—"}</td>
                  <td className={TH}>{e.durationMs.toFixed(1)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {page && page.dropped > 0 ? (
        <p className="m-0 text-xs">
          {page.dropped} older failures were dropped (the buffer keeps the newest {page.capacity}).
        </p>
      ) : null}
      <p className="m-0 text-xs">A request ID matches the X-Request-ID header and the server log line; there is no page to look a run up by it.</p>
    </Panel>
  );
}
