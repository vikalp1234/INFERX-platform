import { type FormEvent, useId, useState } from "react";
import { ApiError } from "../../domain/api-error";
import type { Experiment, ExperimentRun } from "../../domain/experiment";
import { ErrorAlert, toFailure } from "./ErrorAlert";

export interface RunnerView {
  start: (experimentId: string, prompt: string | null) => void;
  cancel: () => void;
  run: ExperimentRun | null;
  isActive: boolean;
  isGone: boolean;
  elapsedSeconds: number;
  error: unknown;
}

interface Props {
  experiment: Experiment | null;
  runner: RunnerView;
  /** Set (with the reason) when starting is not possible: demo mode or the model is not loaded. */
  disabledReason: string | null;
}

export const MISMATCH_MESSAGE = "That text is not the prompt this experiment was created with.";

function RunState({ run }: { run: ExperimentRun }) {
  const counts = `${run.pointsDone} of ${run.pointsPlanned} points`;
  if (run.status === "completed") return <p role="status" className="m-0">Run completed ({counts}).</p>;
  if (run.status === "cancelled") return <p role="status" className="m-0">Run cancelled after {counts}; partial results are kept.</p>;
  if (run.status === "failed") {
    return (
      <p role="status" className="m-0">
        Run failed ({run.errorCode ?? "unknown error"}), {counts} done.
        {run.errorCode === "interrupted" ? " The server restarted during this run." : ""}
      </p>
    );
  }
  return null;
}

export function ExperimentRunPanel({ experiment, runner, disabledReason }: Props) {
  const id = useId();
  const [prompt, setPrompt] = useState("");
  const [missing, setMissing] = useState(false);
  const needsPrompt = experiment?.kind === "repeat";
  const blocked = disabledReason !== null || runner.isActive;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (experiment === null || blocked) return;
    const text = needsPrompt ? prompt : null;
    if (needsPrompt && prompt.trim() === "") {
      setMissing(true);
      return;
    }
    setMissing(false);
    setPrompt("");
    runner.start(experiment.experimentId, text);
  };

  const err = runner.error;
  const mismatch = err instanceof ApiError && err.code === "prompt_hash_mismatch";

  return (
    <section aria-label="Run" className="grid grid-cols-1 gap-3">
      {experiment !== null ? (
        <form onSubmit={submit} noValidate aria-label="Run experiment" className="grid grid-cols-1 gap-3">
          <h3 className="m-0 text-base font-semibold">Run “{experiment.name}”</h3>
          {needsPrompt ? (
            <div className="flex flex-col gap-1">
              <label htmlFor={`${id}-prompt`} className="font-medium">
                Prompt text to repeat
              </label>
              <textarea id={`${id}-prompt`} value={prompt} rows={3} onChange={(e) => setPrompt(e.target.value)} className="rounded border p-2" style={{ borderColor: "var(--border)", background: "var(--surface)" }} />
              <span className="text-sm break-all">
                Must match the stored identity: SHA-256 <code>{experiment.promptSha256 ?? "not recorded"}</code> ({experiment.promptChars ?? "?"} characters). The text is not kept.
              </span>
            </div>
          ) : (
            <p className="m-0 text-sm">Sweep prompts are rebuilt from a synthetic recipe with the loaded model’s tokenizer.</p>
          )}
          {missing ? (
            <p role="alert" className="m-0 rounded p-3" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
              Enter the prompt text to repeat.
            </p>
          ) : null}
          {disabledReason ? <p className="m-0 text-sm">{disabledReason}</p> : null}
          <div>
            <button type="submit" disabled={blocked} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
              Run experiment
            </button>
          </div>
        </form>
      ) : (
        <p className="m-0">Select an experiment to run it.</p>
      )}
      {runner.isActive ? (
        <div>
          <p role="status" className="m-0 font-medium">
            Running experiment… {runner.run ? `${runner.run.pointsDone}/${runner.run.pointsPlanned} points, ` : ""}
            {runner.elapsedSeconds}s — this holds the model until it finishes.
          </p>
          <p className="m-0 text-sm">Cancel takes effect after the current generation finishes; closing this page does not stop the run.</p>
          <button type="button" onClick={runner.cancel} className="mt-2 rounded border px-4 py-2 font-medium" style={{ borderColor: "var(--border)" }}>
            Cancel run
          </button>
        </div>
      ) : null}
      {runner.isGone ? <p role="status" className="m-0">The run is no longer available (the server may have restarted). Check the results below.</p> : null}
      {runner.run && !runner.isActive ? <RunState run={runner.run} /> : null}
      {mismatch ? (
        <div role="alert" className="rounded p-3" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          <p className="m-0">{MISMATCH_MESSAGE}</p>
          {err.requestId ? <p className="m-0 text-sm">Request ID: {err.requestId}</p> : null}
        </div>
      ) : err ? (
        <ErrorAlert failure={toFailure(err)} />
      ) : null}
    </section>
  );
}
