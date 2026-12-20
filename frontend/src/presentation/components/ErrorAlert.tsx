import { ApiError } from "../../domain/api-error";
import { WORKER_UNAVAILABLE_TEXT } from "../../domain/benchmark";

export interface Failure {
  message: string;
  requestId: string | null;
}

export function toFailure(err: unknown): Failure {
  if (err instanceof ApiError) {
    const message = err.code === "worker_unavailable" ? WORKER_UNAVAILABLE_TEXT : err.message;
    return { message, requestId: err.requestId };
  }
  return { message: "Something went wrong.", requestId: null };
}

/** Error text is rendered as text only; the request ID helps correlate with server logs. */
export function ErrorAlert({ failure }: { failure: Failure }) {
  return (
    <div role="alert" className="rounded p-3" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
      <p className="m-0">{failure.message}</p>
      {failure.requestId ? <p className="m-0 text-sm">Request ID: {failure.requestId}</p> : null}
    </div>
  );
}
