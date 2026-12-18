import { type CapabilityName, type EngineInfo, capabilityReason } from "../../domain/engine";
import { type FormEvent, useId, useState } from "react";
import { type BenchmarkRequest, validateBenchmarkRequest } from "../../domain/benchmark";
import { DEFAULT_GENERATE_REQUEST, MAX_PROMPT_CHARS } from "../../domain/generation";
import { Field } from "./Field";

interface Props {
  running: boolean;
  progress: { done: number; total: number; attempt?: number } | null;
  elapsedSeconds: number;
  onCancel: () => void;
  /** Set (with the reason) when running is not possible, e.g. demo mode. */
  disabledReason: string | null;
  onSubmit: (req: BenchmarkRequest) => void;
  /** What the server's engine supports; null when the server did not report one. */
  engine: EngineInfo | null;
}

const num = (s: string): number => (s.trim() === "" ? Number.NaN : Number(s));
const numOrNull = (s: string): number | null => (s.trim() === "" ? null : Number(s));

export const BENCHMARK_LIMITS_COPY =
  "Basic benchmark: not a benchmark protocol. Runs on the server, one at a time. Cancel takes effect after the current generation finishes; closing this page does not stop it, and reopening shows the running benchmark.";

export function BenchmarkForm({ running, progress, elapsedSeconds, onCancel, disabledReason: baseReason, onSubmit, engine }: Props) {
  const disabledReason = baseReason ?? capabilityReason(engine, "token_timings");
  const off = (name: CapabilityName) => capabilityReason(engine, name);
  const promptId = useId();
  const [prompt, setPrompt] = useState("");
  const [maxNew, setMaxNew] = useState("16");
  const [temperature, setTemperature] = useState("0");
  const [topK, setTopK] = useState("");
  const [topP, setTopP] = useState("");
  const [penalty, setPenalty] = useState("1");
  const [seed, setSeed] = useState("");
  const [warmup, setWarmup] = useState("1");
  const [measured, setMeasured] = useState("3");
  const [label, setLabel] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (running || disabledReason) return;
    const req: BenchmarkRequest = {
      ...DEFAULT_GENERATE_REQUEST,
      prompt,
      maxNewTokens: num(maxNew),
      temperature: num(temperature),
      topK: off("top_k") ? null : numOrNull(topK),
      topP: off("top_p") ? null : numOrNull(topP),
      repetitionPenalty: off("repetition_penalty") ? 1 : num(penalty),
      seed: off("seed") ? null : numOrNull(seed),
      warmupRuns: num(warmup),
      measuredRuns: num(measured),
      label: label.trim() === "" ? null : label,
    };
    const found = validateBenchmarkRequest(req);
    setProblems(found);
    if (found.length === 0) onSubmit(req);
  };

  return (
    <form onSubmit={submit} noValidate aria-label="Benchmark settings" className="grid grid-cols-1 gap-4">
      <p className="m-0 text-sm">{BENCHMARK_LIMITS_COPY}</p>
      <div className="flex flex-col gap-1">
        <label htmlFor={promptId} className="font-medium">
          Prompt
        </label>
        <textarea id={promptId} value={prompt} rows={3} onChange={(e) => setPrompt(e.target.value)} className="rounded border p-2" style={{ borderColor: "var(--border)", background: "var(--surface)" }} />
        <span className="text-sm">
          {prompt.length} / {MAX_PROMPT_CHARS}. The prompt is sent to the server for this run only and is not stored.
        </span>
      </div>
      <p className="m-0 text-xs">Percentiles need enough samples: p95 needs ≥ 20 runs, p99 needs ≥ 100 (protocol inferx-bench-1).</p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Field label="Max new tokens" value={maxNew} onChange={setMaxNew} hint="1–256" />
        <Field label="Temperature" value={temperature} onChange={setTemperature} hint="0 = greedy" />
        <Field label="Top-k" value={topK} onChange={setTopK} hint="blank = off" disabledReason={off("top_k")} />
        <Field label="Top-p" value={topP} onChange={setTopP} hint="blank = off" disabledReason={off("top_p")} />
        <Field label="Repetition penalty" value={penalty} onChange={setPenalty} disabledReason={off("repetition_penalty")} />
        <Field label="Seed" value={seed} onChange={setSeed} hint="blank = random" disabledReason={off("seed")} />
        <Field label="Warm-up runs" value={warmup} onChange={setWarmup} hint="0–5, discarded" />
        <Field label="Measured runs" value={measured} onChange={setMeasured} hint="1–200" />
        <Field label="Label (optional)" value={label} onChange={setLabel} hint="letters, digits, space . _ -" />
      </div>
      {problems.length > 0 ? (
        <ul role="alert" className="m-0 list-disc rounded p-3 pl-6" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      {disabledReason ? <p className="m-0 text-sm">{disabledReason}</p> : null}
      {running ? (
        <p role="status" className="m-0 font-medium">
          Running benchmark… {progress && progress.attempt !== undefined && progress.attempt > 1 ? `Attempt ${progress.attempt} — ` : ""}
          {progress ? `${progress.done}/${progress.total} measured runs, ` : ""}
          {elapsedSeconds}s — this holds the model until it finishes.
        </p>
      ) : null}
      <div>
        <button type="submit" disabled={running || disabledReason !== null} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Run benchmark
        </button>
        {running ? (
          <button type="button" onClick={onCancel} className="ml-3 rounded border px-4 py-2 font-medium" style={{ borderColor: "var(--border)" }}>
            Cancel benchmark
          </button>
        ) : null}
      </div>
    </form>
  );
}
