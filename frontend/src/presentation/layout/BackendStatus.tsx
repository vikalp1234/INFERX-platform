import { useApi } from "../../application/api-context";
import { useModelStatus } from "../../application/queries";

/** Live mode only: an unobtrusive alert when the backend cannot be reached. Never shows demo data. */
export function BackendStatus() {
  const api = useApi();
  const status = useModelStatus();
  if (api.mode !== "live" || !status.isError) return null;
  return (
    <div role="alert" className="px-4 py-2 text-sm" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
      Backend unreachable — the API did not answer. Data on this page may be out of date.
    </div>
  );
}
