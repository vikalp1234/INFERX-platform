import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../../application/api-context";
import { useModelStatus } from "../../application/queries";
import { useGeneration } from "../../application/use-generation";
import { GenerationForm } from "../components/GenerationForm";
import { GenerationMetricsPanel } from "../components/GenerationMetricsPanel";
import { StreamOutput } from "../components/StreamOutput";

const DEBOUNCE_MS = 400;

function useTokenEstimate(prompt: string): number | null {
  const api = useApi();
  const [result, setResult] = useState<{ prompt: string; count: number } | null>(null);
  useEffect(() => {
    if (prompt.trim() === "") return;
    const ac = new AbortController();
    const timer = setTimeout(() => {
      api
        .tokenize(prompt, ac.signal)
        .then((r) => {
          if (!ac.signal.aborted) setResult({ prompt, count: r.tokenCount });
        })
        .catch(() => {
          if (!ac.signal.aborted) setResult(null);
        });
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      ac.abort();
    };
  }, [api, prompt]);
  return result !== null && result.prompt === prompt ? result.count : null;
}

const NOT_READY: Record<string, string> = {
  loading: "The model is loading; generation is available once it is ready.",
  unloading: "The model is unloading, so it cannot generate.",
  error: "The model is in an error state; reload it from the Model registry.",
};
const notReadyReason = (state: string | undefined): string => NOT_READY[state ?? ""] ?? "The model is not loaded, so it cannot generate.";

export function PlaygroundPage() {
  const api = useApi();
  const status = useModelStatus();
  const { state, start, stop } = useGeneration();
  const [prompt, setPrompt] = useState("");
  const estimate = useTokenEstimate(prompt);
  const streaming = state.phase === "streaming";

  const notReady = api.mode === "live" && status.data !== undefined && status.data.state !== "ready" && status.data.state !== "busy";
  const disabledReason = notReady ? notReadyReason(status.data?.state) : null;

  return (
    <div className="grid grid-cols-1 gap-6">
      <h1 className="text-2xl font-bold">Playground</h1>
      <p className="m-0">Send a prompt to the model and watch the response stream in, with per-run timing.</p>
      <GenerationForm streaming={streaming} disabledReason={disabledReason} onSubmit={start} onStop={stop} onPromptChange={setPrompt} engine={status.data?.engine ?? null} />
      {notReady ? (
        <p className="m-0">
          Load a model in the <Link to="/registry">Model registry</Link> first.
        </p>
      ) : null}
      {estimate !== null ? (
        <p className="m-0 text-sm">
          Prompt tokens: {estimate} {api.mode === "demo" ? "(demo)" : "(measured by the model tokenizer)"}
        </p>
      ) : null}
      <StreamOutput state={state} />
      {state.done ? <GenerationMetricsPanel metrics={state.done.metrics} /> : null}
    </div>
  );
}
