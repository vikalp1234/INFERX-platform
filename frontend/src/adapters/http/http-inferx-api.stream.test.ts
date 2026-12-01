import { describe, expect, it, vi } from "vitest";
import type { StreamEvent } from "../../domain/generation";
import { HttpInferxApi } from "./http-inferx-api";

const enc = new TextEncoder();
const req = { prompt: "hi", maxNewTokens: 4, temperature: 0, topK: null, topP: null, repetitionPenalty: 1, seed: null };
const sse = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
const tok = (index: number, text: string) => sse("token", { index, text });
const DONE = sse("done", {
  request_id: "r1",
  finish_reason: "length",
  prompt_tokens: 3,
  output_tokens: 2,
  metrics: {
    ttft_ms: { value: 70, provenance: "measured" },
    tpot_ms: { value: 25, provenance: "measured" },
    decode_tps: { value: 40, provenance: "measured" },
    total_ms: { value: 120, provenance: "measured" },
    kv_cache_bytes_estimate: { value: 4096, provenance: "derived_from_model_config" },
  },
});

function streamResponse(chunks: string[], opts: { cancel?: () => void; failAfter?: boolean } = {}): Response {
  let i = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(c) {
      if (i < chunks.length) {
        c.enqueue(enc.encode(chunks[i++]));
      } else if (opts.failAfter) {
        c.error(new TypeError("connection reset"));
      } else {
        c.close();
      }
    },
    cancel: opts.cancel,
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}
const apiFor = (res: Response | (() => Response)) =>
  new HttpInferxApi("http://api.test", vi.fn(() => Promise.resolve(typeof res === "function" ? res() : res)) as unknown as typeof fetch);

async function all(gen: AsyncGenerator<StreamEvent>): Promise<StreamEvent[]> {
  const out: StreamEvent[] = [];
  for await (const e of gen) out.push(e);
  return out;
}
const ctl = () => new AbortController().signal;

describe("HttpInferxApi.streamGenerate", () => {
  it("yields tokens then done with mapped provenance, and posts the right request", async () => {
    const fetchFn = vi.fn(() => Promise.resolve(streamResponse([tok(0, "Hel"), tok(1, "lo"), DONE])));
    const api = new HttpInferxApi("http://api.test", fetchFn as unknown as typeof fetch);
    const events = await all(api.streamGenerate(req, ctl()));
    expect(events.map((e) => e.type)).toEqual(["token", "token", "done"]);
    const done = events[2]!;
    if (done.type !== "done") throw new Error("expected done");
    expect(done.metrics.ttft).toEqual({ value: 70, provenance: "measured" });
    expect(done.metrics.kvCacheBytes).toEqual({ value: 4096, provenance: "derived" });
    expect(done).toMatchObject({ requestId: "r1", finishReason: "length", promptTokens: 3, outputTokens: 2 });
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://api.test/v1/generate/stream");
    expect((init.headers as Record<string, string>)["Accept"]).toBe("text/event-stream");
    expect(JSON.parse(init.body as string)).toMatchObject({ prompt: "hi", max_new_tokens: 4, top_k: null });
  });
  it("yields a mid-stream error event and ends", async () => {
    const err = sse("error", { error: { code: "inference_failed", message: "boom", request_id: "r2" } });
    const events = await all(apiFor(streamResponse([tok(0, "a"), err, tok(1, "ignored")])).streamGenerate(req, ctl()));
    expect(events).toEqual([
      { type: "token", index: 0, text: "a" },
      { type: "error", code: "inference_failed", message: "boom", requestId: "r2" },
    ]);
  });
  it("reports stream_ended_unexpectedly when the body ends without a terminal event", async () => {
    const events = await all(apiFor(streamResponse([tok(0, "a")])).streamGenerate(req, ctl()));
    expect(events.at(-1)).toMatchObject({ type: "error", code: "stream_ended_unexpectedly", requestId: null });
  });
  it.each([
    [409, "model_not_loaded"],
    [429, "overloaded"],
    [422, "invalid_request"],
  ])("throws ApiError for pre-stream %i before any event", async (status, code) => {
    const res = () => new Response(JSON.stringify({ error: { code, message: "nope", request_id: "rid-3" } }), { status });
    const gen = apiFor(res).streamGenerate(req, ctl());
    await expect(gen.next()).rejects.toMatchObject({ code, status, requestId: "rid-3" });
  });
  it("stops on abort and cancels the reader", async () => {
    const cancel = vi.fn();
    const ac = new AbortController();
    const gen = apiFor(streamResponse([tok(0, "a"), tok(1, "b"), tok(2, "c"), DONE], { cancel })).streamGenerate(req, ac.signal);
    expect((await gen.next()).value).toMatchObject({ type: "token", index: 0 });
    ac.abort();
    expect((await gen.next()).done).toBe(true);
    expect(cancel).toHaveBeenCalled();
  });
  it("yields network_error when the stream is reset mid-way", async () => {
    const events = await all(apiFor(streamResponse([tok(0, "a")], { failAfter: true })).streamGenerate(req, ctl()));
    expect(events.at(-1)).toMatchObject({ type: "error", code: "network_error" });
  });
  it("yields network_error when fetch itself fails", async () => {
    const api = new HttpInferxApi("http://api.test", vi.fn(() => Promise.reject(new TypeError("down"))) as unknown as typeof fetch);
    await expect(all(api.streamGenerate(req, ctl()))).rejects.toMatchObject({ code: "network_error" });
  });
  it("passes hostile token text through verbatim, ignores unknown events and events after done", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    const events = await all(apiFor(streamResponse([sse("ping", {}), tok(0, evil), DONE, tok(1, "late")])).streamGenerate(req, ctl()));
    expect(events.map((e) => e.type)).toEqual(["token", "done"]);
    expect(events[0]).toMatchObject({ text: evil });
  });
});
