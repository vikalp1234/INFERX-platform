import { describe, expect, it } from "vitest";
import { DEFAULT_GENERATE_REQUEST, type GenerateRequest, validateGenerateRequest } from "./generation";

const ok: GenerateRequest = { ...DEFAULT_GENERATE_REQUEST, prompt: "hello" };
const problems = (o: Partial<GenerateRequest>) => validateGenerateRequest({ ...ok, ...o });

describe("validateGenerateRequest", () => {
  it("accepts valid greedy and sampled requests", () => {
    expect(problems({})).toEqual([]);
    expect(problems({ temperature: 0.7, topK: 40, topP: 0.9, seed: 3, repetitionPenalty: 1.1 })).toEqual([]);
  });
  it("rejects empty, blank and oversized prompts", () => {
    expect(problems({ prompt: "" })).toEqual(["Prompt must not be empty."]);
    expect(problems({ prompt: "   " })).toHaveLength(1);
    expect(problems({ prompt: "x".repeat(4001) })[0]).toContain("4000");
    expect(problems({ prompt: "x".repeat(4000) })).toEqual([]);
  });
  it("rejects out-of-range max_new_tokens", () => {
    expect(problems({ maxNewTokens: 0 })[0]).toContain("max_new_tokens");
    expect(problems({ maxNewTokens: 257 })[0]).toContain("max_new_tokens");
    expect(problems({ maxNewTokens: 1.5 })[0]).toContain("max_new_tokens");
    expect(problems({ maxNewTokens: 256 })).toEqual([]);
  });
  it("rejects bad sampling values with the server wording", () => {
    expect(problems({ temperature: -1 })).toContain("temperature must be >= 0");
    expect(problems({ temperature: 1, topP: 0 })).toContain("top_p must be in (0, 1]");
    expect(problems({ temperature: 1, topP: 1.5 })).toContain("top_p must be in (0, 1]");
    expect(problems({ temperature: 1, topK: 0 })).toContain("top_k must be an integer >= 1");
    expect(problems({ seed: -1 })).toContain("seed must be an integer >= 0");
    expect(problems({ repetitionPenalty: 0 })).toContain("repetition_penalty must be > 0");
    expect(problems({ temperature: Number.NaN })).toContain("temperature must be >= 0");
  });
  it("rejects top_k/top_p with greedy decoding", () => {
    expect(problems({ topK: 5 })).toContain("top_k/top_p require temperature > 0 (temperature 0 is greedy)");
    expect(problems({ topP: 0.5 })).toHaveLength(1);
  });
});
