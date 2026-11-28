import { formatMetric } from "../../domain/format";
import type { Metric } from "../../domain/provenance";
import { ProvenanceBadge } from "./ProvenanceBadge";

interface Props {
  metric: Metric;
  unit: string;
  label: string;
  /** TPOT and decode TPS are undefined for runs with fewer than two output tokens. */
  needsTwoTokens?: boolean;
}

/** The only component that renders a metric value. It always shows the provenance badge. */
export function MetricValue({ metric, unit, label, needsTwoTokens = false }: Props) {
  const text = formatMetric(metric, unit);
  const missing = text === "n/a";
  return (
    <span>
      <span className="sr-only">{label}: </span>
      {missing && needsTwoTokens ? "n/a (needs ≥ 2 output tokens)" : text}
      <ProvenanceBadge provenance={metric.provenance} />
    </span>
  );
}
