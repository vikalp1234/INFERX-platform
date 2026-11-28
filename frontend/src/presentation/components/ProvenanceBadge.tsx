import type { Provenance } from "../../domain/provenance";

const STYLE: Record<Provenance, { bg: string; fg: string; title: string }> = {
  measured: { bg: "var(--ok-bg)", fg: "var(--ok-fg)", title: "Observed by the backend while running the model" },
  derived: { bg: "var(--surface)", fg: "var(--fg)", title: "Computed from configuration or model architecture" },
  demo: { bg: "var(--warn-bg)", fg: "var(--warn-fg)", title: "Synthetic sample data, not a measurement" },
};

export function ProvenanceBadge({ provenance }: { provenance: Provenance }) {
  const style = STYLE[provenance];
  return (
    <span title={style.title} className="ml-1 rounded px-1.5 py-0.5 text-xs font-semibold" style={{ background: style.bg, color: style.fg }}>
      {provenance}
    </span>
  );
}
