import { useApi } from "../../application/api-context";
import { useModelStatus } from "../../application/queries";
import { ApiError } from "../../domain/api-error";

/** Codes that mean the API answered: it is reachable, so say what it said. */
const EXPLAINED: Record<string, string> = {
  persistence_unavailable: "The server's database is unavailable. Data on this page may be out of date.",
  rate_limited: "Too many requests for this access key. Wait a moment and try again.",
};

/** Live mode only: an unobtrusive alert when the backend cannot be reached or says why it refused.
 * Never shows demo data. */
export function BackendStatus() {
  const api = useApi();
  const status = useModelStatus();
  if (api.mode !== "live" || !status.isError) return null;
  const code = status.error instanceof ApiError ? status.error.code : null;
  if (code === "unauthorized") return null; // the access key panel explains this one
  return (
    <div role="alert" className="px-4 py-2 text-sm" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
      {(code !== null && EXPLAINED[code]) || "Backend unreachable — the API did not answer. Data on this page may be out of date."}
    </div>
  );
}
