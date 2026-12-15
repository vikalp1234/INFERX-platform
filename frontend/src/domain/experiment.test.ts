import { describe, expect, it } from "vitest";
import { type ExperimentRequest, SWEEP_TARGET_TOKENS, isRunActive, validateExperimentRequest } from "./experiment";

const repeat: ExperimentRequest = { name: "repeat-1", question: "Is it stable?", kind: "repeat", prompt: "hello world", sweepTargets: null, warmupRuns: 1, measuredRuns: 20, maxNewTokens: null };
const sweep: ExperimentRequest = { ...repeat, name: "sweep-1", kind: "context_sweep", prompt: null, sweepTargets: [16, 64] };

describe("validateExperimentRequest", () => {
  it("accepts a valid repeat and a valid sweep", () => {
    expect(validateExperimentRequest(repeat)).toEqual([]);
    expect(validateExperimentRequest(sweep)).toEqual([]);
  });
  it("rejects bad names", () => {
    for (const name of ["=cmd", "", " lead", "x".repeat(65)]) {
      expect(validateExperimentRequest({ ...repeat, name }).join(" ")).toMatch(/Name/);
    }
    expect(validateExperimentRequest({ ...repeat, name: "x".repeat(64) })).toEqual([]);
  });
  it("checks the question length and control characters but allows newlines", () => {
    expect(validateExperimentRequest({ ...repeat, question: "" }).join(" ")).toMatch(/Question/);
    expect(validateExperimentRequest({ ...repeat, question: "q".repeat(501) }).join(" ")).toMatch(/Question/);
    expect(validateExperimentRequest({ ...repeat, question: "a\u0007b" }).join(" ")).toMatch(/Question/);
    expect(validateExperimentRequest({ ...repeat, question: "a\nb" })).toEqual([]);
    expect(validateExperimentRequest({ ...repeat, question: "q".repeat(500) })).toEqual([]);
  });
  it("needs a prompt for repeat and forbids it for sweeps", () => {
    expect(validateExperimentRequest({ ...repeat, prompt: "" }).join(" ")).toMatch(/prompt/i);
    expect(validateExperimentRequest({ ...repeat, prompt: null }).join(" ")).toMatch(/prompt/i);
    expect(validateExperimentRequest({ ...repeat, sweepTargets: [16] }).join(" ")).toMatch(/targets/i);
    expect(validateExperimentRequest({ ...sweep, prompt: "x" }).join(" ")).toMatch(/prompt/i);
  });
  it("needs 1 to 7 distinct allowed sweep targets", () => {
    expect(SWEEP_TARGET_TOKENS).toEqual([16, 32, 64, 128, 256, 512, 768]);
    expect(validateExperimentRequest({ ...sweep, sweepTargets: [] }).join(" ")).toMatch(/target/i);
    expect(validateExperimentRequest({ ...sweep, sweepTargets: null }).join(" ")).toMatch(/target/i);
    expect(validateExperimentRequest({ ...sweep, sweepTargets: [16, 16] }).join(" ")).toMatch(/target/i);
    expect(validateExperimentRequest({ ...sweep, sweepTargets: [17] }).join(" ")).toMatch(/target/i);
    expect(validateExperimentRequest({ ...sweep, sweepTargets: [...SWEEP_TARGET_TOKENS] })).toEqual([]);
  });
  it("bounds warm-up and measured runs", () => {
    expect(validateExperimentRequest({ ...repeat, measuredRuns: 0 }).join(" ")).toMatch(/measured/i);
    expect(validateExperimentRequest({ ...repeat, measuredRuns: 201 }).join(" ")).toMatch(/measured/i);
    expect(validateExperimentRequest({ ...repeat, measuredRuns: 200 })).toEqual([]);
    expect(validateExperimentRequest({ ...repeat, warmupRuns: 6 }).join(" ")).toMatch(/warm-up/i);
    expect(validateExperimentRequest({ ...repeat, warmupRuns: -1 }).join(" ")).toMatch(/warm-up/i);
    expect(validateExperimentRequest({ ...repeat, warmupRuns: 1.5 }).join(" ")).toMatch(/warm-up/i);
  });
  it("bounds max new tokens when given", () => {
    expect(validateExperimentRequest({ ...repeat, maxNewTokens: 0 }).join(" ")).toMatch(/new tokens/i);
    expect(validateExperimentRequest({ ...repeat, maxNewTokens: 8 })).toEqual([]);
  });
});

describe("isRunActive", () => {
  it("is true only for running", () => {
    const base = { runId: "r", experimentId: "e", createdAt: new Date(), finishedAt: null, errorCode: null, pointsPlanned: 1, pointsDone: 0 };
    expect(isRunActive({ ...base, status: "running" })).toBe(true);
    expect(isRunActive({ ...base, status: "completed" })).toBe(false);
    expect(isRunActive(null)).toBe(false);
  });
});
