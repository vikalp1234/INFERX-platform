import { useId, useMemo, useState } from "react";
import { useApi } from "../../application/api-context";
import { useLastRun } from "../../application/last-run-context";
import { useRun, useRuns } from "../../application/queries";
import { ApiError } from "../../domain/api-error";
import { MAX_PROMPT_CHARS } from "../../domain/generation";
import { formatDateTime } from "../../domain/format";
import type { Metric } from "../../domain/provenance";
import type { RunDetail } from "../../domain/run";
import { type RunTimeline, buildTimeline } from "../../domain/timeline";
import type { TokenizeResult } from "../../domain/tokenize";
import { TokenTimelineChart } from "../charts/TokenTimelineChart";
import { MetricValue } from "../components/MetricValue";
import { PhaseDiagram } from "../components/PhaseDiagram";
import { TokenChips } from "../components/TokenChips";

type Failure = { message: string; requestId: string | null };

function toFailure(err: unknown): Failure {
  if (err instanceof ApiError) return { message: err.message, requestId: err.requestId };
  return { message: "Something went wrong.", requestId: null };
}

function Alert({ failure }: { failure: Failure }) {
  return (
    <div role="alert" className="rounded p-3" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
      <p className="m-0">{failure.message}</p>
      {failure.requestId ? <p className="m-0 text-sm">Request ID: {failure.requestId}</p> : null}
    </div>
  );
}

function TokenizationSection() {
  const api = useApi();
  const id = useId();
  const [text, setText] = useState("");
  const [result, setResult] = useState<TokenizeResult | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [busy, setBusy] = useState(false);
  const tooLong = text.length > MAX_PROMPT_CHARS;
  const disabled = busy || text.trim() === "" || tooLong;

  const run = () => {
    setBusy(true);
    setFailure(null);
    api
      .tokenize(text)
      .then(setResult)
      .catch((err: unknown) => {
        setResult(null);
        setFailure(toFailure(err));
      })
      .finally(() => setBusy(false));
  };

  return (
    <section aria-labelledby={`${id}-h`} className="grid gap-3">
      <h2 id={`${id}-h`} className="text-xl font-semibold">
        Tokenization
      </h2>
      <label htmlFor={`${id}-t`} className="font-medium">
        Text to tokenize
      </label>
      <textarea
        id={`${id}-t`}
        value={text}
        rows={3}
        onChange={(e) => setText(e.target.value)}
        className="rounded border p-2"
        style={{ borderColor: "var(--border)", background: "var(--surface)" }}
      />
      {tooLong ? <p className="m-0 text-sm">Text must be at most {MAX_PROMPT_CHARS} characters.</p> : null}
      <div>
        <button type="button" onClick={run} disabled={disabled} className="rounded border px-4 py-2 font-medium disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
          Tokenize
        </button>
      </div>
      {failure ? <Alert failure={failure} /> : null}
      {result ? (
        <>
          <p className="m-0 text-sm">
            {result.tokenCount} tokens {api.mode === "demo" ? "(demo: split on whitespace, not a real tokenizer)" : "(measured by the model tokenizer)"}
          </p>
          <TokenChips tokens={result.tokens} />
          <p className="m-0 text-xs">· = space, ↵ = newline, → = tab. Text you enter is not stored.</p>
        </>
      ) : null}
    </section>
  );
}

function TimelineTable({ run, timeline }: { run: RunDetail; timeline: RunTimeline }) {
  const provenance = run.source === "demo" ? "demo" : "measured";
  const ms = (value: number): Metric => ({ value, provenance });
  return (
    <div className="overflow-x-auto">
      <table aria-label="Per-token timing" className="w-full text-left text-sm">
        <thead>
          <tr>
            {["Interval", "Start", "End", "Duration"].map((h) => (
              <th key={h} scope="col" className="px-2 py-1">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {timeline.segments.map((s) => (
            <tr key={s.index} className="border-t" style={{ borderColor: "var(--border)" }}>
              <th scope="row" className="px-2 py-1 font-normal">
                {s.index === 0 ? "Before token 1 (TTFT)" : `Token ${s.index} → ${s.index + 1}`}
              </th>
              <td className="px-2 py-1">
                <MetricValue metric={ms(s.startMs)} unit="ms" label="Start" />
              </td>
              <td className="px-2 py-1">
                <MetricValue metric={ms(s.endMs)} unit="ms" label="End" />
              </td>
              <td className="px-2 py-1">
                <MetricValue metric={ms(s.durationMs)} unit="ms" label="Duration" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RunTimelineView({ run }: { run: RunDetail }) {
  const timeline = useMemo<RunTimeline | RangeError>(() => {
    try {
      return buildTimeline(run.tokenOffsetsNs, run.total.value);
    } catch (err) {
      return err as RangeError;
    }
  }, [run]);
  if (timeline instanceof RangeError) {
    return <Alert failure={{ message: "This run's timing data is invalid and cannot be shown.", requestId: run.requestId }} />;
  }
  if (run.status !== "completed" || timeline.segments.length === 0) {
    return <p>This run has no per-token timing to show (status: {run.status}).</p>;
  }
  const mean: Metric = { value: timeline.meanDecodeIntervalMs, provenance: run.source === "demo" ? "demo" : "measured" };
  const summary = `${timeline.segments.length} tokens: first token after ${timeline.ttftMs?.toFixed(1)} ms.`;
  return (
    <div className="grid gap-3">
      <p className="m-0">{summary}</p>
      <p className="m-0">
        Mean decode interval: {mean.value === null ? "n/a" : <MetricValue metric={mean} unit="ms" label="Mean decode interval" />}
      </p>
      <TokenTimelineChart timeline={timeline} />
      <TimelineTable run={run} timeline={timeline} />
    </div>
  );
}

function RunSection() {
  const id = useId();
  const { lastRunId, lastKvBytes } = useLastRun();
  const runs = useRuns({ limit: 10, offset: 0 });
  const [picked, setPicked] = useState<string | null>(null);
  const items = runs.data?.items ?? [];
  const effective = picked ?? lastRunId ?? items[0]?.requestId ?? null;
  const run = useRun(effective);
  const options = effective !== null && !items.some((r) => r.requestId === effective) ? [effective, ...items.map((r) => r.requestId)] : items.map((r) => r.requestId);
  const kv = effective !== null && effective === lastRunId ? lastKvBytes : null;

  return (
    <>
      <section aria-labelledby={`${id}-h`} className="grid gap-3">
        <h2 id={`${id}-h`} className="text-xl font-semibold">
          Run timeline
        </h2>
        {runs.isPending ? <p aria-busy="true">Loading runs…</p> : null}
        {runs.isError ? <p role="alert">Could not load runs. Try again shortly.</p> : null}
        {runs.isSuccess && options.length === 0 ? <p>No runs yet — generate something in the Playground first.</p> : null}
        {options.length > 0 ? (
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-s`} className="font-medium">
              Run
            </label>
            <select id={`${id}-s`} value={effective ?? ""} onChange={(e) => setPicked(e.target.value)} className="rounded border p-2" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
              {options.map((rid) => {
                const summary = items.find((r) => r.requestId === rid);
                return (
                  <option key={rid} value={rid}>
                    {summary ? `${formatDateTime(summary.createdAt)} — ${rid}` : rid}
                  </option>
                );
              })}
            </select>
          </div>
        ) : null}
        {run.isPending && effective !== null ? <p aria-busy="true">Loading run…</p> : null}
        {run.isError ? <Alert failure={toFailure(run.error)} /> : null}
        {run.isSuccess ? <RunTimelineView run={run.data} /> : null}
        <p className="m-0 text-sm">
          TTFT covers tokenization, prefill and first-token selection; Transformers exposes no separate prefill timer. The request-start boundary includes tokenization and excludes queue wait.
        </p>
      </section>
      <section aria-labelledby={`${id}-kv`} className="grid gap-2">
        <h2 id={`${id}-kv`} className="text-xl font-semibold">
          KV cache
        </h2>
        {kv ? (
          <p className="m-0">
            <MetricValue metric={kv} unit="bytes" label="KV cache" /> — estimated from model config, not measured.
          </p>
        ) : (
          <p className="m-0">Not stored for past runs. Generate in the Playground to see the estimate for that run.</p>
        )}
      </section>
    </>
  );
}

export function VisualizerPage() {
  return (
    <div className="grid gap-8">
      <h1 className="text-2xl font-bold">Inference visualizer</h1>
      <TokenizationSection />
      <RunSection />
      <section aria-labelledby="phase-h" className="grid gap-2">
        <h2 id="phase-h" className="text-xl font-semibold">
          Prefill and decode
        </h2>
        <PhaseDiagram />
      </section>
    </div>
  );
}
