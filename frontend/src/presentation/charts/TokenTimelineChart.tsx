import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { RunTimeline } from "../../domain/timeline";

/** Visual only (aria-hidden); the segments table is the text alternative. */
export function TokenTimelineChart({ timeline }: { timeline: RunTimeline }) {
  const data = timeline.segments.map((s) => ({ name: s.index === 0 ? "TTFT" : `#${s.index}`, ms: s.durationMs }));
  return (
    <div aria-hidden="true" style={{ width: "100%", height: 220 }}>
      <ResponsiveContainer>
        <BarChart data={data}>
          <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis dataKey="name" stroke="var(--muted)" />
          <YAxis stroke="var(--muted)" unit=" ms" />
          <Tooltip />
          <Bar dataKey="ms" name="Interval (ms)" fill="var(--accent)" isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
