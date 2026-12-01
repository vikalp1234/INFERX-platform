import { describe, expect, it } from "vitest";
import type { StreamEvent } from "../../domain/generation";
import { DemoInferxApi } from "./demo-inferx-api";
import { DEMO_STREAM_TEXT } from "./fixtures";

const req = { prompt: "x", maxNewTokens: 8, temperature: 0, topK: null, topP: null, repetitionPenalty: 1, seed: null };
const api = new DemoInferxApi();

describe("DemoInferxApi.streamGenerate", () => {
  it("streams the fixed synthetic sentence and ends with a demo-provenance done", async () => {
    const events: StreamEvent[] = [];
    for await (const e of api.streamGenerate(req, new AbortController().signal)) events.push(e);
    const text = events.flatMap((e) => (e.type === "token" ? [e.text] : [])).join("");
    expect(text).toBe(DEMO_STREAM_TEXT);
    expect(DEMO_STREAM_TEXT).toBe("Synthetic sample text for illustration.");
    const done = events.at(-1)!;
    if (done.type !== "done") throw new Error("expected done");
    for (const m of [done.metrics.ttft, done.metrics.tpot, done.metrics.decodeTps, done.metrics.total]) {
      expect(m.provenance).toBe("demo");
    }
    expect(done.metrics.kvCacheBytes?.provenance).toBe("demo");
    expect(events.filter((e) => e.type === "done")).toHaveLength(1);
  });
  it("is deterministic", async () => {
    const run = async () => {
      const out: StreamEvent[] = [];
      for await (const e of api.streamGenerate(req, new AbortController().signal)) out.push(e);
      return out;
    };
    expect(await run()).toEqual(await run());
  });
  it("stops when aborted", async () => {
    const ac = new AbortController();
    const seen: StreamEvent[] = [];
    for await (const e of api.streamGenerate(req, ac.signal)) {
      seen.push(e);
      ac.abort();
    }
    expect(seen).toHaveLength(1);
    expect(seen[0]!.type).toBe("token");
  });
});
