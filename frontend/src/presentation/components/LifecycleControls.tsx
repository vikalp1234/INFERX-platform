import { useRef, useState } from "react";
import { useApi } from "../../application/api-context";
import { useLoadModel, useUnloadModel } from "../../application/mutations";
import { ApiError } from "../../domain/api-error";
import type { ModelStatus } from "../../domain/model";
import { ConfirmDialog } from "./ConfirmDialog";

function unavailableReason(status: ModelStatus, demo: boolean): string | null {
  if (demo) return "Model control is unavailable in demo mode.";
  if (!status.controlEnabled) return "Model control is disabled on the server (INFERX_MODEL_CONTROL_ENABLED=false).";
  switch (status.state) {
    case "loading":
    case "unloading":
      return `The model is ${status.state}; controls are unavailable until it settles.`;
    case "busy":
      return "The model is busy serving inference; controls are unavailable until it finishes.";
    case "unknown":
      return "The model state is unknown to this build; controls are unavailable.";
    default:
      return null;
  }
}

function errorText(error: unknown): { message: string; requestId: string | null } {
  if (error instanceof ApiError) return { message: error.message, requestId: error.requestId };
  return { message: "The request failed. Try again shortly.", requestId: null };
}

export function LifecycleControls({ status }: { status: ModelStatus }) {
  const demo = useApi().mode === "demo";
  const load = useLoadModel();
  const unload = useUnloadModel();
  const [confirming, setConfirming] = useState(false);
  const inFlight = useRef(false);
  const unloadButton = useRef<HTMLButtonElement>(null);

  const pending = load.isPending || unload.isPending;
  const reason = unavailableReason(status, demo);
  const blocked = reason !== null || pending;
  const canLoad = !blocked && (status.state === "unloaded" || status.state === "error");
  const canUnload = !blocked && (status.state === "ready" || status.state === "error");
  const error = load.error ?? unload.error;

  const run = (mutate: typeof load.mutate) => {
    if (inFlight.current) return;
    inFlight.current = true;
    mutate(undefined, { onSettled: () => (inFlight.current = false) });
  };

  const confirmUnload = () => {
    setConfirming(false);
    run(unload.mutate);
  };

  return (
    <div>
      <div role="group" aria-label="Model controls" aria-busy={pending} className="flex flex-wrap gap-2">
        <button type="button" disabled={!canLoad} onClick={() => run(load.mutate)} className="rounded border px-3 py-2 disabled:opacity-50" style={{ borderColor: "var(--border)" }}>
          Load model
        </button>
        <button ref={unloadButton} type="button" disabled={!canUnload} onClick={() => setConfirming(true)} className="rounded border px-3 py-2 disabled:opacity-50" style={{ borderColor: "var(--border)" }}>
          Unload model
        </button>
      </div>
      {reason !== null && (
        <p data-testid="control-explanation" className="mt-2 text-sm" style={{ color: "var(--muted)" }}>
          {reason}
        </p>
      )}
      {error !== null && (
        <p role="alert" className="mt-2 rounded px-3 py-2 text-sm" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          {errorText(error).message}
          {errorText(error).requestId !== null && <span className="block">Request ID: {errorText(error).requestId}</span>}
        </p>
      )}
      {confirming && (
        <ConfirmDialog
          title="Unload the model?"
          description="Unloading frees memory. Requests will fail with model_not_loaded until it is loaded again. Unloading is refused while inference is running."
          confirmLabel="Unload"
          onConfirm={confirmUnload}
          onCancel={() => setConfirming(false)}
          returnFocusTo={unloadButton}
        />
      )}
    </div>
  );
}
