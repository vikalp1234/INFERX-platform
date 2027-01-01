// @vitest-environment jsdom
/// <reference types="node" />
import { execFileSync } from "node:child_process";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { HttpInferxApi } from "../src/adapters/http/http-inferx-api";
import { App } from "../src/app/App";
import { createAccessKeyStore } from "../src/application/access-key";
import { DEFAULT_GENERATE_REQUEST } from "../src/domain/generation";
import { testQueryClient } from "../src/test/render-app";
import { BACKEND_DIR, type FakeServer, startFakeServer } from "./fake-server";

// A second server with INFERX_API_KEY_AUTH=true (FAKE model). The app runs in jsdom, not in a real
// browser: these tests say nothing about layout or about browser CORS preflight.
let server: FakeServer;

beforeAll(async () => {
  server = await startFakeServer(
    { INFERX_API_KEY_AUTH: "true", INFERX_API_KEY_REQUESTS_PER_MINUTE: "0" },
    ["--generate-delay-s", "0.3"], // slow enough that a benchmark job stays running
  );
});
afterAll(() => server?.stop());
afterEach(cleanup);

const keysCli = (...args: string[]) =>
  execFileSync("uv", ["run", "python", "-m", "app.bootstrap.keys_cli", ...args], {
    cwd: BACKEND_DIR,
    env: { ...process.env, INFERX_DATABASE_URL: server.databaseUrl },
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  }).trim();

/** A new key, made the way an operator makes one. */
const createKey = () => {
  const key = keysCli("create", "--name", "e2e");
  return { key, id: key.split("_")[1]! };
};

/** What one open page holds: its own key store and its own client. */
function page(key?: string) {
  const store = createAccessKeyStore();
  if (key !== undefined) store.set(key);
  return { store, api: new HttpInferxApi(server.baseUrl, undefined, store) };
}

describe("with API keys required", () => {
  it("leaves /health open", async () => {
    expect((await fetch(`${server.baseUrl}/health`)).status).toBe(200);
  });

  it("refuses a request without a key and asks for one", async () => {
    const { api, store } = page();
    await expect(api.listRuns({ limit: 10, offset: 0 })).rejects.toMatchObject({ code: "unauthorized", status: 401 });
    expect(store.status()).toBe("needed");
  });

  it("refuses a key that was never issued", async () => {
    const { api, store } = page(`ifx_00000000_${"A".repeat(43)}`);
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "unauthorized", status: 401 });
    expect(store.status()).toBe("rejected");
  });

  it("streams with an issued key", async () => {
    const { api } = page(createKey().key);
    await api.loadModel();
    const types: string[] = [];
    for await (const event of api.streamGenerate({ ...DEFAULT_GENERATE_REQUEST, prompt: "hello", maxNewTokens: 2 }, new AbortController().signal)) {
      types.push(event.type);
    }
    expect(types).toEqual(["token", "token", "done"]);
  });

  it("stops accepting a key once it is revoked", async () => {
    const { key, id } = createKey();
    const { api, store } = page(key);
    await api.getModelStatus();
    keysCli("revoke", id);
    await expect(api.getModelStatus()).rejects.toMatchObject({ code: "unauthorized", status: 401 });
    expect(store.status()).toBe("rejected");
  });

  it("shows a running benchmark again after a reload, once the key is entered", async () => {
    const { key } = createKey();
    const before = page(key);
    await before.api.loadModel();
    const job = await before.api.startBenchmarkJob({ ...DEFAULT_GENERATE_REQUEST, prompt: "hello", maxNewTokens: 2, warmupRuns: 0, measuredRuns: 100, label: "e2e-reload" });

    // The reload: a new page that holds no key.
    const reloaded = page();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/benchmarks"]}>
        <App api={reloaded.api} accessKey={reloaded.store} queryClient={testQueryClient()} />
      </MemoryRouter>,
    );
    await user.type(await screen.findByLabelText("Access key", {}, { timeout: 10_000 }), key);
    await user.click(screen.getByRole("button", { name: "Use key" }));

    // Wait for the job's progress, not just the button: a click before the job's status has loaded
    // does nothing.
    await screen.findByText(/\/100 measured runs/, {}, { timeout: 10_000 });
    await user.click(screen.getByRole("button", { name: "Cancel benchmark" }));
    await waitFor(async () => expect((await before.api.getBenchmarkJob(job.jobId)).status).toBe("cancelled"), { timeout: 15_000 });
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});
