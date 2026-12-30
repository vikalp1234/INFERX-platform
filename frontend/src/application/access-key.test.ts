import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { HttpInferxApi } from "../adapters/http/http-inferx-api";
import { BASE, modelBody } from "../test/msw-handlers";
import { server } from "../test/server";
import { createAccessKeyStore } from "./access-key";

const newKey = () => `ifx_${crypto.randomUUID()}`;
const refusal = (code: string, status = 401) =>
  HttpResponse.json({ error: { code, message: "no", request_id: "r" } }, { status });

describe("access key store", () => {
  it("asks for a key after a request without one is refused", () => {
    const store = createAccessKeyStore();
    const listener = vi.fn();
    store.subscribe(listener);
    expect(store.status()).toBe("open");
    store.refuse(null);
    expect(store.status()).toBe("needed");
    expect(listener).toHaveBeenCalled();
  });

  it("drops a key that was refused and keeps saying so", () => {
    const store = createAccessKeyStore();
    const key = newKey();
    store.set(key);
    store.refuse(key);
    expect([store.status(), store.key()]).toEqual(["rejected", null]);
    store.refuse(null);
    expect(store.status()).toBe("rejected");
  });

  it("ignores a late refusal of a request sent before the key was entered", () => {
    const store = createAccessKeyStore();
    const key = newKey();
    store.set(key);
    store.refuse(null);
    expect([store.status(), store.key()]).toEqual(["open", key]);
  });
});

describe("HttpInferxApi with an access key", () => {
  const seen: (string | null)[] = [];
  const types: (string | null)[] = [];
  const record = ({ request }: { request: Request }) => {
    seen.push(request.headers.get("authorization"));
    types.push(request.headers.get("content-type"));
  };

  it("sends the key on JSON calls and on the stream, keeping other headers", async () => {
    seen.length = types.length = 0;
    server.use(
      http.get(`${BASE}/v1/model`, (info) => (record(info), HttpResponse.json(modelBody))),
      http.post(`${BASE}/v1/generate/stream`, (info) => (record(info), new HttpResponse("", { status: 200 }))),
    );
    const store = createAccessKeyStore();
    const api = new HttpInferxApi(BASE, undefined, store);
    await api.getModelStatus();
    const key = newKey();
    store.set(key);
    await api.getModelStatus();
    const request = { prompt: "hi", maxNewTokens: 1, temperature: 0, topK: null, topP: null, repetitionPenalty: 1, seed: null };
    for await (const _ of api.streamGenerate(request, new AbortController().signal)) void _;
    expect(seen).toEqual([null, `Bearer ${key}`, `Bearer ${key}`]);
    expect(types[2]).toBe("application/json");
  });

  it.each([
    ["unauthorized", 401, "needed"],
    ["unauthorized_worker", 401, "open"],
    ["internal_error", 500, "open"],
  ])("treats %s (%i) as %s", async (code, status, expected) => {
    server.use(http.get(`${BASE}/v1/model`, () => refusal(code, status)));
    const store = createAccessKeyStore();
    await expect(new HttpInferxApi(BASE, undefined, store).getModelStatus()).rejects.toThrow();
    expect(store.status()).toBe(expected);
  });
});
