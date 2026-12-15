import { type FormEvent, useId, useState } from "react";
import { type CapabilityName, type EngineInfo, capabilityReason } from "../../domain/engine";
import { type EvaluationRequest, type EvaluatorInfo, type SampleDataset, validateEvaluationRequest } from "../../domain/evaluation";
import { DEFAULT_GENERATE_REQUEST } from "../../domain/generation";
import { Field } from "./Field";

interface Props {
  running: boolean;
  progress: { done: number; total: number } | null;
  elapsedSeconds: number;
  onCancel: () => void;
  /** Set (with the reason) when running is not possible, e.g. demo mode. */
  disabledReason: string | null;
  onSubmit: (req: EvaluationRequest) => void;
  engine: EngineInfo | null;
  evaluators: EvaluatorInfo[];
  samples: SampleDataset[];
}

const num = (s: string): number => (s.trim() === "" ? Number.NaN : Number(s));
const numOrNull = (s: string): number | null => (s.trim() === "" ? null : Number(s));

export const EVALUATION_LIMITS_COPY =
  "One evaluator on one dataset: a score says how this model did on these items with this configuration, nothing more. Runs on the server, one job at a time. Cancel takes effect after the current item; closing this page does not stop it. Your dataset is sent once, held in server memory only for the run, and never stored; only scores, timings and output hashes are kept.";

export function EvaluationForm({ running, progress, elapsedSeconds, onCancel, disabledReason: baseReason, onSubmit, engine, evaluators, samples }: Props) {
  const disabledReason = baseReason ?? capabilityReason(engine, "token_timings");
  const off = (name: CapabilityName) => capabilityReason(engine, name);
  const uid = useId();
  const [source, setSource] = useState<"sample" | "paste">("sample");
  const [sampleId, setSampleId] = useState("sample-arithmetic-v1");
  const [evaluatorName, setEvaluatorName] = useState("exact_match");
  const [dataset, setDataset] = useState("");
  const [dsName, setDsName] = useState("");
  const [dsSource, setDsSource] = useState("");
  const [dsLicence, setDsLicence] = useState("");
  const [maxNew, setMaxNew] = useState("16");
  const [temperature, setTemperature] = useState("0");
  const [topK, setTopK] = useState("");
  const [topP, setTopP] = useState("");
  const [penalty, setPenalty] = useState("1");
  const [seed, setSeed] = useState("");
  const [label, setLabel] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  const effectiveSample = samples.some((s) => s.id === sampleId) ? sampleId : (samples[0]?.id ?? sampleId);
  const effectiveEvaluator = evaluators.some((e) => e.name === evaluatorName) ? evaluatorName : (evaluators[0]?.name ?? evaluatorName);
  const chosenEvaluator = evaluators.find((e) => e.name === effectiveEvaluator) ?? null;
  const chosenSample = samples.find((s) => s.id === effectiveSample) ?? null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (running || disabledReason) return;
    const pasted = source === "paste";
    const req: EvaluationRequest = {
      ...DEFAULT_GENERATE_REQUEST,
      dataset: pasted ? dataset : null,
      sampleDataset: pasted ? null : effectiveSample,
      provenance: pasted ? { name: dsName, source: dsSource, licence: dsLicence } : null,
      evaluator: effectiveEvaluator,
      label: label.trim() === "" ? null : label,
      maxNewTokens: num(maxNew),
      temperature: num(temperature),
      topK: off("top_k") ? null : numOrNull(topK),
      topP: off("top_p") ? null : numOrNull(topP),
      repetitionPenalty: off("repetition_penalty") ? 1 : num(penalty),
      seed: off("seed") ? null : numOrNull(seed),
    };
    const found = validateEvaluationRequest(req);
    setProblems(found);
    if (found.length > 0) return;
    onSubmit(req);
  };

  // Once the server has accepted the job the page keeps no copy of the pasted text. Until then it
  // stays, so a rejected dataset (for example a line number to fix) can be corrected and resent.
  const [wasRunning, setWasRunning] = useState(running);
  if (running !== wasRunning) {
    setWasRunning(running);
    if (running) setDataset("");
  }

  const box = { borderColor: "var(--border)", background: "var(--surface)" } as const;
  return (
    <form onSubmit={submit} noValidate aria-label="Evaluation settings" className="grid grid-cols-1 gap-4">
      <p className="m-0 text-sm">{EVALUATION_LIMITS_COPY}</p>
      <fieldset className="grid grid-cols-1 gap-2 rounded border p-3" style={{ borderColor: "var(--border)" }}>
        <legend className="px-1 font-medium">Dataset</legend>
        <label className="flex items-center gap-2">
          <input type="radio" name={`${uid}-source`} checked={source === "sample"} onChange={() => setSource("sample")} />
          Use a bundled sample
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" name={`${uid}-source`} checked={source === "paste"} onChange={() => setSource("paste")} />
          Paste my own dataset
        </label>
        {source === "sample" ? (
          <div className="flex flex-col gap-1">
            <label htmlFor={`${uid}-sample`} className="text-sm font-medium">
              Sample dataset
            </label>
            <select id={`${uid}-sample`} value={effectiveSample} onChange={(e) => setSampleId(e.target.value)} className="rounded border p-2" style={box}>
              {samples.length === 0 ? <option value={effectiveSample}>{effectiveSample}</option> : null}
              {samples.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.itemCount} items)
                </option>
              ))}
            </select>
            {chosenSample ? (
              <span className="text-xs">
                Source: {chosenSample.source}. Licence: {chosenSample.licence}.
              </span>
            ) : null}
          </div>
        ) : (
          <>
            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-ds`} className="text-sm font-medium">
                Dataset (JSON Lines)
              </label>
              <textarea id={`${uid}-ds`} value={dataset} rows={5} onChange={(e) => setDataset(e.target.value)} aria-describedby={`${uid}-ds-hint`} className="rounded border p-2 font-mono text-sm" style={box} />
              <span id={`${uid}-ds-hint`} className="text-xs">
                One JSON object per line with string fields &quot;prompt&quot; and &quot;reference&quot;. Up to the server&apos;s item and size limits. Sent once; cleared from this page when the server accepts it.
              </span>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <TextField label="Dataset name" value={dsName} onChange={setDsName} />
              <TextField label="Dataset source" value={dsSource} onChange={setDsSource} />
              <TextField label="Dataset licence" value={dsLicence} onChange={setDsLicence} />
            </div>
          </>
        )}
      </fieldset>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${uid}-ev`} className="font-medium">
          Evaluator
        </label>
        <select id={`${uid}-ev`} value={effectiveEvaluator} onChange={(e) => setEvaluatorName(e.target.value)} className="rounded border p-2" style={box}>
          {evaluators.length === 0 ? <option value={effectiveEvaluator}>{effectiveEvaluator}</option> : null}
          {evaluators.map((e) => (
            <option key={e.name} value={e.name}>
              {e.name} (v{e.version})
            </option>
          ))}
        </select>
        {chosenEvaluator ? <p className="m-0 text-sm">{chosenEvaluator.limitations}</p> : null}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Field label="Max new tokens" value={maxNew} onChange={setMaxNew} hint="1–256" />
        <Field label="Temperature" value={temperature} onChange={setTemperature} hint="0 = greedy" />
        <Field label="Top-k" value={topK} onChange={setTopK} hint="blank = off" disabledReason={off("top_k")} />
        <Field label="Top-p" value={topP} onChange={setTopP} hint="blank = off" disabledReason={off("top_p")} />
        <Field label="Repetition penalty" value={penalty} onChange={setPenalty} disabledReason={off("repetition_penalty")} />
        <Field label="Seed" value={seed} onChange={setSeed} hint="blank = random" disabledReason={off("seed")} />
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
          Evaluating… {progress ? `item ${progress.done} of ${progress.total} finished, ` : ""}
          {elapsedSeconds}s — this holds the model until it finishes.
        </p>
      ) : null}
      <div>
        <button type="submit" disabled={running || disabledReason !== null} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Run evaluation
        </button>
        {running ? (
          <button type="button" onClick={onCancel} className="ml-3 rounded border px-4 py-2 font-medium" style={{ borderColor: "var(--border)" }}>
            Cancel evaluation
          </button>
        ) : null}
      </div>
    </form>
  );
}

function TextField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input id={id} value={value} onChange={(e) => onChange(e.target.value)} className="rounded border px-2 py-1" style={{ borderColor: "var(--border)", background: "var(--surface)" }} />
    </div>
  );
}
