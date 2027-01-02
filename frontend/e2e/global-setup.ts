import type { TestProject } from "vitest/node";
import { startFakeServer } from "./fake-server";

declare module "vitest" {
  export interface ProvidedContext {
    baseUrl: string;
  }
}

/** One server, authentication off, shared by the tests that use `inject("baseUrl")`. */
export default async function setup(project: TestProject) {
  // Pinned so that a shell with authentication on cannot change what these tests mean.
  const server = await startFakeServer({ INFERX_API_KEY_AUTH: "false" });
  project.provide("baseUrl", server.baseUrl);
  return server.stop;
}
