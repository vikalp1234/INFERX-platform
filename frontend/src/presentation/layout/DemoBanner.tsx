import { useApi } from "../../application/api-context";

export function DemoBanner() {
  const api = useApi();
  if (api.mode !== "demo") return null;
  return (
    <div role="status" className="px-4 py-2 text-sm font-semibold" style={{ background: "var(--warn-bg)", color: "var(--warn-fg)" }}>
      Demo mode — sample data, not measurements
    </div>
  );
}
