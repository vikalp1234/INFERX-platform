import type { ModelStatus } from "../../domain/model";

const LABEL: Record<ModelStatus["state"], string> = {
  unloaded: "Unloaded",
  loading: "Loading",
  ready: "Ready",
  busy: "Busy",
  unloading: "Unloading",
  error: "Error",
  unknown: "Unknown",
};

export function StateBadge({ state }: { state: ModelStatus["state"] }) {
  const bad = state === "error";
  const good = state === "ready";
  const bg = bad ? "var(--err-bg)" : good ? "var(--ok-bg)" : "var(--surface)";
  const fg = bad ? "var(--err-fg)" : good ? "var(--ok-fg)" : "var(--fg)";
  return (
    <span data-state={state} className="rounded px-2 py-0.5 text-sm font-semibold" style={{ background: bg, color: fg }}>
      {LABEL[state]}
    </span>
  );
}
