import { useApi } from "../../application/api-context";
import { useModelStatus } from "../../application/queries";
import { ApiError } from "../../domain/api-error";

/** The API answered and said no: it is reachable, and the page explains why itself. */
const ANSWERED = ["unauthorized", "rate_limited"];

/** Live mode only: an unobtrusive alert when the backend cannot be reached. Never shows demo data. */
export function BackendStatus() {
  const api = useApi();
  const status = useModelStatus();
  if (api.mode !== "live" || !status.isError) return null;
  if (status.error instanceof ApiError && ANSWERED.includes(status.error.code)) return null;
  return (
    <div role="alert" className="px-4 py-2 text-sm" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
      Backend unreachable — the API did not answer. Data on this page may be out of date.
    </div>
  );
}
