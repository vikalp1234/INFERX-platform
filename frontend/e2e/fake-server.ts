/// <reference types="node" />
import { type ChildProcess, spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

export const BACKEND_DIR = resolve(import.meta.dirname, "../../backend");

function freePort(): Promise<number> {
  return new Promise((resolvePort, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolvePort(port));
    });
  });
}

async function waitForHealth(baseUrl: string, child: ChildProcess, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`backend exited early with code ${child.exitCode}`);
    try {
      const res = await fetch(`${baseUrl}/health`);
      if (res.ok) return;
    } catch {
      // not up yet
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("backend did not become healthy in time");
}

export interface FakeServer {
  baseUrl: string;
  /** SQLite URL of the server's temporary database (for the key CLI). */
  databaseUrl: string;
  stop(): void;
}

/** Starts the fake-model backend on a dynamic port with a temporary database. */
export async function startFakeServer(env: Record<string, string> = {}, args: string[] = []): Promise<FakeServer> {
  const dir = mkdtempSync(join(tmpdir(), "inferx-e2e-"));
  const port = await freePort();
  const db = join(dir, "e2e.db");
  const child = spawn("uv", ["run", "python", "-m", "tests.e2e_fake_server", "--port", String(port), "--db", db, ...args], {
    cwd: BACKEND_DIR,
    env: { ...process.env, ...env },
    stdio: ["ignore", "inherit", "inherit"],
  });
  const stop = () => {
    child.kill("SIGTERM");
    rmSync(dir, { recursive: true, force: true });
  };
  const baseUrl = `http://127.0.0.1:${port}`;
  try {
    await waitForHealth(baseUrl, child, 60_000);
  } catch (err) {
    stop();
    throw err;
  }
  return { baseUrl, databaseUrl: `sqlite:///${db}`, stop };
}
