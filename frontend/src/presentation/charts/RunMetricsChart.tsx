import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { rangeOf } from "../../domain/format";
import type { RunSummary } from "../../domain/run";

function describe(label: string, unit: string, values: Array<number | null>): string {
  const range = rangeOf(values);
  if (range === null) return `${label}: no values`;
  return `${label}: ${range.min.toFixed(1)} to ${range.max.toFixed(1)} ${unit}`;
}

/** Visual only (aria-hidden); the runs table and the summary sentence are the text alternative. */
export function RunMetricsChart({ runs }: { runs: RunSummary[] }) {
  const chronological = [...runs].reverse();
  const data = chronological.map((r, i) => ({ n: i + 1, ttft: r.ttft.value, tps: r.decodeTps.value }));
  const label = runs.length === 1 ? "1 run" : `${runs.length} runs`;
  const summary = `Chart of ${label}, oldest to newest. ${describe("TTFT", "ms", data.map((d) => d.ttft))}; ${describe(
    "Decode TPS",
    "tokens/s",
    data.map((d) => d.tps),
  )}. The table above is the text alternative.`;
  return (
    <figure className="m-0">
      <div aria-hidden="true" style={{ width: "100%", height: 240 }}>
        <ResponsiveContainer>
          <LineChart data={data}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis dataKey="n" stroke="var(--muted)" />
            <YAxis yAxisId="ms" stroke="var(--muted)" />
            <YAxis yAxisId="tps" orientation="right" stroke="var(--muted)" />
            <Tooltip />
            <Legend />
            <Line yAxisId="ms" dataKey="ttft" name="TTFT (ms)" stroke="var(--accent)" strokeWidth={2} dot={{ r: 4 }} connectNulls={false} isAnimationActive={false} />
            <Line yAxisId="tps" dataKey="tps" name="Decode TPS (tokens/s)" stroke="var(--fg)" strokeWidth={2} strokeDasharray="6 4" dot={{ r: 4, strokeWidth: 2 }} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="mt-2 text-sm" style={{ color: "var(--muted)" }}>
        {summary}
      </figcaption>
    </figure>
  );
}
