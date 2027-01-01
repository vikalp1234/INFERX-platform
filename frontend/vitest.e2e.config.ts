import { defineConfig } from "vitest/config";

// End-to-end: the real HttpInferxApi against a real uvicorn process (fake model). No browser; the
// API key tests also render the real app in jsdom.
export default defineConfig({
  test: {
    environment: "node",
    include: ["e2e/**/*.e2e.test.{ts,tsx}"],
    globalSetup: ["./e2e/global-setup.ts"],
    testTimeout: 30_000,
    hookTimeout: 90_000,
    fileParallelism: false,
  },
});
