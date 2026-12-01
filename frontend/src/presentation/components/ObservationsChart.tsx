import { CartesianGrid, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { BenchmarkObservation } from "../../domain/benchmark";

/** Raw per-run values as dots (no aggregates). Visual only; the observations table is the
 * text alternative. */
export function ObservationsChart({ observations }: { observations: BenchmarkObservation[] }) {
  const ttft = observations.flatMap((o) => (o.ttftMs === null ? [] : [{ run: o.index + 1, ms: o.ttftMs }]));
  const total = observations.map((o) => ({ run: o.index + 1, ms: o.totalMs }));
  return (
    <div aria-hidden="true" style={{ width: "100%", height: 220 }}>
      <ResponsiveContainer>
        <ScatterChart>
          <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis type="number" dataKey="run" name="Run" allowDecimals={false} stroke="var(--muted)" />
          <YAxis type="number" dataKey="ms" name="ms" stroke="var(--muted)" />
          <Tooltip />
          <Legend />
          <Scatter name="TTFT (ms)" data={ttft} fill="var(--accent)" isAnimationActive={false} />
          <Scatter name="Total (ms)" data={total} fill="var(--fg)" shape="diamond" isAnimationActive={false} />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
