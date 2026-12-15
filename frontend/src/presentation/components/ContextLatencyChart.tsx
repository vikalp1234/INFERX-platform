import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ContextRow } from "../../domain/experiment-chart";

/** Median latency against observed prompt length. Visual only; the table beside it is the
 * text alternative. */
export function ContextLatencyChart({ rows }: { rows: ContextRow[] }) {
  return (
    <div aria-hidden="true" style={{ width: "100%", height: 240 }}>
      <ResponsiveContainer>
        <LineChart data={rows}>
          <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis type="number" dataKey="observedTokens" name="Prompt tokens" domain={["dataMin", "dataMax"]} stroke="var(--muted)" />
          <YAxis stroke="var(--muted)" />
          <Tooltip />
          <Legend />
          <Line type="monotone" dataKey="medianTtftMs" name="Median TTFT (ms)" stroke="var(--accent)" connectNulls={false} isAnimationActive={false} />
          <Line type="monotone" dataKey="medianTotalMs" name="Median total (ms)" stroke="var(--fg)" connectNulls={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
