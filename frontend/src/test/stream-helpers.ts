import type { GenerateRequest, GenerationMetrics, StreamEvent } from "../domain/generation";

/** A controllable fake stream: push events, end it, and observe abort / generator return. */
export function makeStream() {
  const queue: StreamEvent[] = [];
  let wake: (() => void) | null = null;
  let closed = false;
  const state = { started: 0, returned: false, signal: undefined as AbortSignal | undefined, request: undefined as GenerateRequest | undefined };
  async function* gen(request: GenerateRequest, signal: AbortSignal): AsyncGenerator<StreamEvent> {
    state.started += 1;
    state.signal = signal;
    state.request = request;
    try {
      for (;;) {
        if (signal.aborted) return;
        const next = queue.shift();
        if (next) {
          yield next;
          continue;
        }
        if (closed) return;
        await new Promise<void>((resolve) => {
          wake = resolve;
          signal.addEventListener("abort", () => resolve(), { once: true });
        });
      }
    } finally {
      state.returned = true;
    }
  }
  return {
    gen,
    state,
    push(...events: StreamEvent[]) {
      queue.push(...events);
      wake?.();
    },
    end() {
      closed = true;
      wake?.();
    },
  };
}

export const tokenEvent = (index: number, text: string): StreamEvent => ({ type: "token", index, text });

export const m = (value: number | null, provenance: "measured" | "derived" = "measured") => ({ value, provenance });

export function doneEvent(over: Partial<Extract<StreamEvent, { type: "done" }>> = {}, metrics: Partial<GenerationMetrics> = {}): StreamEvent {
  return {
    type: "done",
    requestId: "run-live-1",
    finishReason: "length",
    promptTokens: 3,
    outputTokens: 2,
    metrics: { ttft: m(70), tpot: m(25), decodeTps: m(40), total: m(120), kvCacheBytes: m(4096, "derived"), ...metrics },
    ...over,
  };
}
