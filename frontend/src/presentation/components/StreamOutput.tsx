import type { GenerationState } from "../../application/use-generation";

const STATUS: Partial<Record<GenerationState["phase"], string>> = {
  done: "Generation finished",
  stopped: "Stopped",
};

/** Output is plain text (pre-wrap). aria-live stays off while tokens arrive; the separate
 * status message is announced once when generation ends. */
export function StreamOutput({ state }: { state: GenerationState }) {
  const status = state.phase === "error" ? "Generation failed" : STATUS[state.phase];
  return (
    <section aria-labelledby="output-heading" className="grid grid-cols-1 gap-2">
      <h2 id="output-heading" className="text-lg font-semibold">
        Output
      </h2>
      <div
        data-testid="stream-output"
        aria-live="off"
        className="min-h-24 whitespace-pre-wrap break-words rounded border p-3"
        style={{ borderColor: "var(--border)" }}
      >
        {state.text}
      </div>
      <p className="m-0 text-sm">{state.phase === "streaming" ? `Generating… ${state.tokenCount} pieces so far` : null}</p>
      <p role="status" className="m-0 text-sm font-medium">
        {status ?? ""}
      </p>
      {state.phase === "error" && state.error ? (
        <div role="alert" className="rounded p-3" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          <p className="m-0">{state.error.message}</p>
          {state.error.requestId ? <p className="m-0 text-sm">Request ID: {state.error.requestId}</p> : null}
        </div>
      ) : null}
    </section>
  );
}
