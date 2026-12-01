import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../domain/api-error";
import type { GenerateRequest, StreamEvent } from "../domain/generation";
import { useApi } from "./api-context";
import { useLastRun } from "./last-run-context";

type DoneEvent = Extract<StreamEvent, { type: "done" }>;

export interface GenerationState {
  phase: "idle" | "streaming" | "done" | "stopped" | "error";
  text: string;
  tokenCount: number;
  done: DoneEvent | null;
  error: { code: string; message: string; requestId: string | null } | null;
}

const IDLE: GenerationState = { phase: "idle", text: "", tokenCount: 0, done: null, error: null };

const nextFrame = (cb: () => void): number =>
  typeof requestAnimationFrame === "function" ? requestAnimationFrame(cb) : (setTimeout(cb, 16) as unknown as number);
const cancelFrame = (id: number) => (typeof cancelAnimationFrame === "function" ? cancelAnimationFrame(id) : clearTimeout(id));

/** Owns one streaming generation. Text lives in memory only. Tokens are buffered and flushed
 * to state at most once per animation frame so a fast stream does not render once per token. */
export function useGeneration() {
  const api = useApi();
  const { setLastRun } = useLastRun();
  const [state, setState] = useState<GenerationState>(IDLE);
  const controller = useRef<AbortController | null>(null);
  const buffer = useRef({ text: "", count: 0 });
  const frame = useRef<number | null>(null);
  const mounted = useRef(true);

  const flush = useCallback(() => {
    if (frame.current !== null) {
      cancelFrame(frame.current);
      frame.current = null;
    }
    const { text, count } = buffer.current;
    if (count === 0) return;
    buffer.current = { text: "", count: 0 };
    setState((s) => ({ ...s, text: s.text + text, tokenCount: s.tokenCount + count }));
  }, []);

  const schedule = useCallback(() => {
    if (frame.current === null) {
      frame.current = nextFrame(() => {
        frame.current = null;
        if (mounted.current) flush();
      });
    }
  }, [flush]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      controller.current?.abort();
      if (frame.current !== null) cancelFrame(frame.current);
    };
  }, []);

  const start = useCallback(
    (req: GenerateRequest) => {
      if (controller.current !== null) return;
      const ac = new AbortController();
      controller.current = ac;
      buffer.current = { text: "", count: 0 };
      setState({ ...IDLE, phase: "streaming" });
      const fail = (error: NonNullable<GenerationState["error"]>) => {
        flush();
        setState((s) => ({ ...s, phase: "error", error }));
      };
      void (async () => {
        try {
          let ended = false;
          for await (const event of api.streamGenerate(req, ac.signal)) {
            if (ac.signal.aborted || !mounted.current) return;
            if (event.type === "token") {
              buffer.current.text += event.text;
              buffer.current.count += 1;
              schedule();
            } else if (event.type === "done") {
              flush();
              setState((s) => ({ ...s, phase: "done", done: event }));
              if (api.mode === "live" && event.requestId) setLastRun(event.requestId, event.metrics.kvCacheBytes);
              ended = true;
            } else {
              fail({ code: event.code, message: event.message, requestId: event.requestId });
              ended = true;
            }
          }
          if (!ended && !ac.signal.aborted && mounted.current) {
            fail({ code: "stream_ended_unexpectedly", message: "The stream ended unexpectedly.", requestId: null });
          }
        } catch (err) {
          if (ac.signal.aborted || !mounted.current) return;
          if (err instanceof ApiError) fail({ code: err.code, message: err.message, requestId: err.requestId });
          else fail({ code: "unexpected_error", message: "Something went wrong while generating.", requestId: null });
        } finally {
          if (controller.current === ac) controller.current = null;
        }
      })();
    },
    [api, flush, schedule, setLastRun],
  );

  const stop = useCallback(() => {
    const ac = controller.current;
    if (ac === null) return;
    ac.abort();
    controller.current = null;
    flush();
    setState((s) => ({ ...s, phase: "stopped" }));
  }, [flush]);

  const reset = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    buffer.current = { text: "", count: 0 };
    setState(IDLE);
  }, []);

  return { state, start, stop, reset };
}
