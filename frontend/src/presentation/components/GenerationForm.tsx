import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { DEFAULT_GENERATE_REQUEST, type GenerateRequest, MAX_PROMPT_CHARS, validateGenerateRequest } from "../../domain/generation";

interface Props {
  streaming: boolean;
  disabledReason: string | null;
  onSubmit: (req: GenerateRequest) => void;
  onStop: () => void;
  onPromptChange: (prompt: string) => void;
}

const num = (s: string): number => (s.trim() === "" ? Number.NaN : Number(s));
const numOrNull = (s: string): number | null => (s.trim() === "" ? null : Number(s));

function Field({ label, value, onChange, hint }: { label: string; value: string; onChange: (v: string) => void; hint?: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        inputMode="decimal"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="rounded border px-2 py-1"
        style={{ borderColor: "var(--border)", background: "var(--surface)" }}
      />
      {hint ? (
        <span id={`${id}-hint`} className="text-xs">
          {hint}
        </span>
      ) : null}
    </div>
  );
}

export function GenerationForm({ streaming, disabledReason, onSubmit, onStop, onPromptChange }: Props) {
  const promptId = useId();
  const [prompt, setPrompt] = useState("");
  const [maxNew, setMaxNew] = useState(String(DEFAULT_GENERATE_REQUEST.maxNewTokens));
  const [temperature, setTemperature] = useState("0");
  const [topK, setTopK] = useState("");
  const [topP, setTopP] = useState("");
  const [penalty, setPenalty] = useState("1");
  const [seed, setSeed] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  const submit = () => {
    if (streaming || disabledReason) return;
    const req: GenerateRequest = {
      prompt,
      maxNewTokens: num(maxNew),
      temperature: num(temperature),
      topK: numOrNull(topK),
      topP: numOrNull(topP),
      repetitionPenalty: num(penalty),
      seed: numOrNull(seed),
    };
    const found = validateGenerateRequest(req);
    setProblems(found);
    if (found.length === 0) onSubmit(req);
  };

  const onFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form onSubmit={onFormSubmit} noValidate aria-label="Generation settings" className="grid gap-4">
      <div className="flex flex-col gap-1">
        <label htmlFor={promptId} className="font-medium">
          Prompt
        </label>
        <textarea
          id={promptId}
          value={prompt}
          rows={5}
          onChange={(e) => {
            setPrompt(e.target.value);
            onPromptChange(e.target.value);
          }}
          onKeyDown={onKeyDown}
          aria-describedby={`${promptId}-count`}
          className="rounded border p-2"
          style={{ borderColor: "var(--border)", background: "var(--surface)" }}
        />
        <span id={`${promptId}-count`} className="text-sm">
          {prompt.length} / {MAX_PROMPT_CHARS}
        </span>
        <span className="text-xs">Press Ctrl+Enter to generate. Your prompt stays in this page and is not stored.</span>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Field label="Max new tokens" value={maxNew} onChange={setMaxNew} hint="1–256" />
        <Field label="Temperature" value={temperature} onChange={setTemperature} hint="0 = greedy" />
        <Field label="Top-k" value={topK} onChange={setTopK} hint="blank = off; needs temperature > 0" />
        <Field label="Top-p" value={topP} onChange={setTopP} hint="blank = off; needs temperature > 0" />
        <Field label="Repetition penalty" value={penalty} onChange={setPenalty} />
        <Field label="Seed" value={seed} onChange={setSeed} hint="blank = random" />
      </div>
      {problems.length > 0 ? (
        <ul role="alert" className="m-0 list-disc rounded p-3 pl-6" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      {disabledReason ? <p className="m-0 text-sm">{disabledReason}</p> : null}
      <div className="flex gap-3">
        <button type="submit" disabled={streaming || disabledReason !== null} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Generate
        </button>
        {streaming ? (
          <button type="button" onClick={onStop} className="rounded border px-4 py-2 font-medium" style={{ borderColor: "var(--border)" }}>
            Stop
          </button>
        ) : null}
      </div>
    </form>
  );
}
