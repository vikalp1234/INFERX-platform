import { describe, expect, it } from "vitest";
import { parseSse } from "./sse";

const enc = new TextEncoder();
function streamOf(chunks: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(c) {
      for (const ch of chunks) c.enqueue(typeof ch === "string" ? enc.encode(ch) : ch);
      c.close();
    },
  });
}
async function collect(chunks: (string | Uint8Array)[]) {
  const out = [];
  for await (const m of parseSse(streamOf(chunks))) out.push(m);
  return out;
}
const EVENT = 'event: token\ndata: {"index":0,"text":" Paris"}\n\n';

describe("parseSse", () => {
  it("parses one event in one chunk", async () => {
    expect(await collect([EVENT])).toEqual([{ event: "token", data: '{"index":0,"text":" Paris"}' }]);
  });
  it("parses the same event split at every byte boundary", async () => {
    const bytes = enc.encode(EVENT + EVENT);
    for (let i = 1; i < bytes.length; i++) {
      const got = await collect([bytes.slice(0, i), bytes.slice(i)]);
      expect(got).toHaveLength(2);
      expect(got[1]).toEqual({ event: "token", data: '{"index":0,"text":" Paris"}' });
    }
  });
  it("parses several events in one chunk", async () => {
    const got = await collect([EVENT + EVENT + 'event: done\ndata: {}\n\n']);
    expect(got.map((m) => m.event)).toEqual(["token", "token", "done"]);
  });
  it("handles CRLF terminators, including a CR/LF split across chunks", async () => {
    const crlf = "event: token\r\ndata: a\r\n\r\n";
    expect(await collect([crlf])).toEqual([{ event: "token", data: "a" }]);
    expect(await collect(["event: token\r\ndata: a\r", "\n\r", "\n"])).toEqual([{ event: "token", data: "a" }]);
  });
  it("ignores comment/keep-alive lines", async () => {
    expect(await collect([": keep-alive\n\n", ": c\nevent: token\ndata: x\n\n"])).toEqual([{ event: "token", data: "x" }]);
  });
  it("joins multi-line data with newlines", async () => {
    expect(await collect(["event: token\ndata: a\ndata: b\n\n"])).toEqual([{ event: "token", data: "a\nb" }]);
  });
  it("drops a trailing partial event without a blank line", async () => {
    expect(await collect([EVENT, "event: token\ndata: partial"])).toHaveLength(1);
  });
  it("decodes an emoji and a CJK character split across chunks", async () => {
    const full = enc.encode('event: token\ndata: {"text":"🌍漢"}\n\n');
    const at = full.indexOf(0xf0) + 2; // inside the 4-byte emoji
    const at2 = full.indexOf(0xe6) + 1; // inside the 3-byte CJK char
    const got = await collect([full.slice(0, at), full.slice(at, at2), full.slice(at2)]);
    expect(JSON.parse(got[0]!.data)).toEqual({ text: "🌍漢" });
  });
  it("keeps a data payload containing 'event: done' as data", async () => {
    const got = await collect(['event: token\ndata: {"text":"event: done"}\n\n']);
    expect(got).toEqual([{ event: "token", data: '{"text":"event: done"}' }]);
  });
  it("defaults the event name to message and strips only one leading space", async () => {
    expect(await collect(["data:  two\n\n"])).toEqual([{ event: "message", data: " two" }]);
  });
  it("cancels the reader when the consumer stops early", async () => {
    let cancelled = false;
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(enc.encode(EVENT));
      },
      cancel() {
        cancelled = true;
      },
    });
    const gen = parseSse(body);
    await gen.next();
    await gen.return(undefined);
    expect(cancelled).toBe(true);
  });
});
