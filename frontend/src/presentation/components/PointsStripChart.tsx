import { CartesianGrid, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { StripColumn } from "../../domain/experiment-chart";

/** Raw per-run values as dots per point, with p50 and p95 markers where the API gave a value.
 * Visual only (aria-hidden); the statistics table is the text alternative. */
export function PointsStripChart({ columns, unit }: { columns: StripColumn[]; unit: string }) {
  const dots = columns.flatMap((c) => c.values.map((v) => ({ point: c.pointIndex + 1, value: v })));
  const marks = (key: "p50" | "p95") => columns.flatMap((c) => (c[key] === null ? [] : [{ point: c.pointIndex + 1, value: c[key] as number }]));
  return (
    <div aria-hidden="true" style={{ width: "100%", height: 240 }}>
      <ResponsiveContainer>
        <ScatterChart>
          <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis type="number" dataKey="point" name="Point" allowDecimals={false} stroke="var(--muted)" />
          <YAxis type="number" dataKey="value" name={unit} stroke="var(--muted)" />
          <Tooltip />
          <Legend />
          <Scatter name={`Runs (${unit})`} data={dots} fill="var(--accent)" isAnimationActive={false} />
          <Scatter name="p50" data={marks("p50")} fill="var(--fg)" shape="diamond" isAnimationActive={false} />
          <Scatter name="p95" data={marks("p95")} fill="var(--fg)" shape="cross" isAnimationActive={false} />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
