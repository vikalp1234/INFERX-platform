import { describe, expect, it } from "vitest";
import { type EngineInfo, capabilityReason, unsupportedControls } from "./engine";

const flags = { streaming: true, cancellation: true, seed: false, top_k: false, top_p: true, repetition_penalty: false, token_timings: true, kv_cache_estimate: true, batching: false, quantization: false };
const engine: EngineInfo = { name: "reduced", version: "0", capabilities: flags, precisions: [] };
const req = { topK: null, topP: null, repetitionPenalty: 1, seed: null };

describe("unsupportedControls", () => {
  it("lists a used control the engine lacks, in a fixed order", () => {
    expect(unsupportedControls({ topK: 5, topP: 0.9, repetitionPenalty: 1.2, seed: 3 }, engine)).toEqual(["top_k", "repetition_penalty", "seed"]);
  });
  it("counts seed 0 as used", () => {
    expect(unsupportedControls({ ...req, seed: 0 }, engine)).toEqual(["seed"]);
  });
  it("does not count null controls or a penalty of 1", () => {
    expect(unsupportedControls(req, engine)).toEqual([]);
  });
  it("claims nothing when the server did not report an engine", () => {
    expect(unsupportedControls({ topK: 5, topP: 0.9, repetitionPenalty: 1.2, seed: 3 }, null)).toEqual([]);
  });
});

describe("capabilityReason", () => {
  it("explains an unsupported capability by engine name", () => {
    expect(capabilityReason(engine, "seed")).toBe("Not supported by the reduced engine.");
  });
  it("is null for a supported capability and for an unknown engine", () => {
    expect(capabilityReason(engine, "top_p")).toBeNull();
    expect(capabilityReason(null, "seed")).toBeNull();
  });
});
