import { describe, expect, it } from "vitest";
import { loadConfig } from "./config";

describe("loadConfig", () => {
  it("defaults to live mode and same origin", () => {
    expect(loadConfig({})).toEqual({ demo: false, apiBaseUrl: "" });
  });
  it("enables demo only for the exact string true", () => {
    expect(loadConfig({ VITE_DEMO_MODE: "true" }).demo).toBe(true);
    for (const v of ["TRUE", "1", "yes", "false", "", undefined]) {
      expect(loadConfig({ VITE_DEMO_MODE: v }).demo).toBe(false);
    }
  });
  it("trims a trailing slash from the base URL", () => {
    expect(loadConfig({ VITE_API_BASE_URL: "http://x.test/" }).apiBaseUrl).toBe("http://x.test");
  });
  it("ignores every other variable", () => {
    const config = loadConfig({ VITE_SECRET_KEY: "s", MODE: "production", VITE_DEMO_MODE: "true" });
    expect(Object.keys(config).sort()).toEqual(["apiBaseUrl", "demo"]);
  });
});
