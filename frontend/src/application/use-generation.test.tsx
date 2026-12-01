import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../domain/api-error";
import { DEFAULT_GENERATE_REQUEST } from "../domain/generation";
import { makeApi } from "../test/fake-api";
import { doneEvent, makeStream, tokenEvent } from "../test/stream-helpers";
import { testQueryClient } from "../test/render-app";
import { ApiProvider } from "./api-context";
import { LastRunProvider, useLastRun } from "./last-run-context";
import { useGeneration } from "./use-generation";

const req = { ...DEFAULT_GENERATE_REQUEST, prompt: "hi" };

function setup(api = makeApi()) {
  let renders = 0;
  const wrapper = ({ children }: { children: ReactNode }) => (
    <ApiProvider api={api}>
      <QueryClientProvider client={testQueryClient()}>
        <LastRunProvider>{children}</LastRunProvider>
      </QueryClientProvider>
    </ApiProvider>
  );
  const hook = renderHook(
    () => {
      renders += 1;
      return { gen: useGeneration(), last: useLastRun() };
    },
    { wrapper },
  );
  return { ...hook, renders: () => renders };
}

describe("useGeneration", () => {
  it("streams tokens in order, then done sets lastRunId", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.push(tokenEvent(0, "Hel"), tokenEvent(1, "lo"), doneEvent());
    await waitFor(() => expect(result.current.gen.state.phase).toBe("done"));
    expect(result.current.gen.state).toMatchObject({ text: "Hello", tokenCount: 2 });
    expect(result.current.last.lastRunId).toBe("run-live-1");
  });
  it("does not set lastRunId in demo mode", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ mode: "demo", streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.push(doneEvent());
    await waitFor(() => expect(result.current.gen.state.phase).toBe("done"));
    expect(result.current.last.lastRunId).toBeNull();
  });
  it("ignores start while streaming (exactly one stream)", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => {
      result.current.gen.start(req);
      result.current.gen.start(req);
    });
    await waitFor(() => expect(s.state.started).toBe(1));
    act(() => result.current.gen.start(req));
    expect(s.state.started).toBe(1);
  });
  it("stop aborts, keeps the text, and allows the next start", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.push(tokenEvent(0, "abc"));
    await waitFor(() => expect(result.current.gen.state.text).toBe("abc"));
    act(() => result.current.gen.stop());
    expect(result.current.gen.state).toMatchObject({ phase: "stopped", text: "abc" });
    expect(s.state.signal?.aborted).toBe(true);
    await waitFor(() => expect(s.state.returned).toBe(true));
    const s2 = makeStream();
    act(() => result.current.gen.start(req));
    expect(result.current.gen.state.phase).toBe("streaming");
    void s2;
  });
  it("shows a pre-stream ApiError as an error state with the request id", async () => {
    const api = makeApi({
      // eslint-disable-next-line require-yield
      streamGenerate: vi.fn(async function* () {
        throw new ApiError("model_not_loaded", "model is not loaded", 409, "rid-7");
      }),
    });
    const { result } = setup(api);
    act(() => result.current.gen.start(req));
    await waitFor(() => expect(result.current.gen.state.phase).toBe("error"));
    expect(result.current.gen.state.error).toEqual({ code: "model_not_loaded", message: "model is not loaded", requestId: "rid-7" });
  });
  it("keeps partial text on a mid-stream error event and on an unexpected end", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.push(tokenEvent(0, "part"), { type: "error", code: "stream_ended_unexpectedly", message: "the stream ended unexpectedly", requestId: null });
    await waitFor(() => expect(result.current.gen.state.phase).toBe("error"));
    expect(result.current.gen.state.text).toBe("part");
    expect(result.current.gen.state.error?.code).toBe("stream_ended_unexpectedly");
  });
  it("treats a generator that ends silently as an error, never a spinner", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.end();
    await waitFor(() => expect(result.current.gen.state.phase).toBe("error"));
  });
  it("batches 256 synchronous tokens into few renders", async () => {
    const s = makeStream();
    const { result, renders } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    await waitFor(() => expect(s.state.started).toBe(1));
    const before = renders();
    s.push(...Array.from({ length: 256 }, (_, i) => tokenEvent(i, "x")), doneEvent());
    await waitFor(() => expect(result.current.gen.state.phase).toBe("done"));
    expect(result.current.gen.state.text).toHaveLength(256);
    expect(renders() - before).toBeLessThanOrEqual(10);
  });
  it("aborts the stream on unmount", async () => {
    const s = makeStream();
    const { result, unmount } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    await waitFor(() => expect(s.state.started).toBe(1));
    unmount();
    await waitFor(() => expect(s.state.returned).toBe(true));
    expect(s.state.signal?.aborted).toBe(true);
  });
  it("reset returns to idle", async () => {
    const s = makeStream();
    const { result } = setup(makeApi({ streamGenerate: s.gen }));
    act(() => result.current.gen.start(req));
    s.push(tokenEvent(0, "a"), doneEvent());
    await waitFor(() => expect(result.current.gen.state.phase).toBe("done"));
    act(() => result.current.gen.reset());
    expect(result.current.gen.state).toMatchObject({ phase: "idle", text: "", done: null, error: null });
  });
});
