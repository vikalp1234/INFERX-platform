import { type FormEvent, useId, useState } from "react";
import { type ExperimentKind, type ExperimentRequest, MAX_QUESTION_CHARS, SWEEP_TARGET_TOKENS, validateExperimentRequest } from "../../domain/experiment";
import { MAX_PROMPT_CHARS } from "../../domain/generation";
import { Field } from "./Field";

interface Props {
  /** Set (with the reason) when creating is not possible, e.g. demo mode. */
  disabledReason: string | null;
  onSubmit: (req: ExperimentRequest) => void;
}

const num = (s: string): number => (s.trim() === "" ? Number.NaN : Number(s));
const DEFAULT_TARGETS: number[] = [16, 64, 128, 256];
const inputStyle = { borderColor: "var(--border)", background: "var(--surface)" };

export function ExperimentForm({ disabledReason, onSubmit }: Props) {
  const id = useId();
  const [kind, setKind] = useState<ExperimentKind>("repeat");
  const [name, setName] = useState("");
  const [question, setQuestion] = useState("");
  const [prompt, setPrompt] = useState("");
  const [targets, setTargets] = useState<number[]>(DEFAULT_TARGETS);
  const [warmup, setWarmup] = useState("1");
  const [measured, setMeasured] = useState("20");
  const [maxNew, setMaxNew] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  const toggle = (t: number) => setTargets((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t].sort((a, b) => a - b)));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (disabledReason) return;
    const req: ExperimentRequest = {
      name,
      question,
      kind,
      prompt: kind === "repeat" ? prompt : null,
      sweepTargets: kind === "context_sweep" ? targets : null,
      warmupRuns: num(warmup),
      measuredRuns: num(measured),
      maxNewTokens: maxNew.trim() === "" ? null : Number(maxNew),
    };
    const found = validateExperimentRequest(req);
    setProblems(found);
    if (found.length > 0) return;
    // The prompt leaves the form the moment it is sent; the page never keeps it.
    setPrompt("");
    onSubmit(req);
  };

  const box = (props: { value: string; onChange: (v: string) => void; label: string; rows: number; hint: string }) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${props.label}`} className="font-medium">
        {props.label}
      </label>
      <textarea id={`${id}-${props.label}`} value={props.value} rows={props.rows} onChange={(e) => props.onChange(e.target.value)} className="rounded border p-2" style={inputStyle} />
      <span className="text-sm">{props.hint}</span>
    </div>
  );

  return (
    <form onSubmit={submit} noValidate aria-label="New experiment" className="grid grid-cols-1 gap-4">
      <fieldset className="m-0 flex flex-wrap gap-4 rounded border p-3" style={{ borderColor: "var(--border)" }}>
        <legend className="px-1 font-medium">Template</legend>
        <label className="flex items-center gap-2">
          <input type="radio" name={`${id}-kind`} checked={kind === "repeat"} onChange={() => setKind("repeat")} />
          Repeat a prompt
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" name={`${id}-kind`} checked={kind === "context_sweep"} onChange={() => setKind("context_sweep")} />
          Context-length sweep
        </label>
      </fieldset>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Field label="Name" value={name} onChange={setName} hint="letters, digits, space . _ - (max 64)" />
        <Field label="Warm-up runs" value={warmup} onChange={setWarmup} hint="0–5, discarded" />
        <Field label="Measured runs" value={measured} onChange={setMeasured} hint="1–200 (p95 needs ≥ 20, p99 needs ≥ 100)" />
        <Field label="Max new tokens (optional)" value={maxNew} onChange={setMaxNew} hint={kind === "context_sweep" ? "blank = 16" : "blank = 64"} />
      </div>
      {box({ value: question, onChange: setQuestion, label: "Question", rows: 2, hint: `${question.length} / ${MAX_QUESTION_CHARS}. What this experiment is meant to find out.` })}
      {kind === "repeat"
        ? box({ value: prompt, onChange: setPrompt, label: "Prompt", rows: 3, hint: `${prompt.length} / ${MAX_PROMPT_CHARS}. Only a SHA-256 and the length are stored; the text is not kept.` })
        : (
          <fieldset className="m-0 rounded border p-3" style={{ borderColor: "var(--border)" }}>
            <legend className="px-1 font-medium">Prompt lengths (tokens)</legend>
            <div className="flex flex-wrap gap-4">
              {SWEEP_TARGET_TOKENS.map((t) => (
                <label key={t} className="flex items-center gap-2">
                  <input type="checkbox" checked={targets.includes(t)} onChange={() => toggle(t)} />
                  {t} tokens
                </label>
              ))}
            </div>
            <p className="m-0 mt-2 text-sm">Synthetic filler text, greedy decoding, 16 new tokens by default; observed token counts are shown per point.</p>
          </fieldset>
        )}
      {problems.length > 0 ? (
        <ul role="alert" className="m-0 list-disc rounded p-3 pl-6" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      {disabledReason ? <p className="m-0 text-sm">{disabledReason}</p> : null}
      <div>
        <button type="submit" disabled={disabledReason !== null} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Create experiment
        </button>
      </div>
    </form>
  );
}
