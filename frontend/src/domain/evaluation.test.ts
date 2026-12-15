import { describe, expect, it } from "vitest";
import { isEvaluationJobActive, scoreText, validateEvaluationRequest } from "./evaluation";

const base = {
  dataset: null,
  sampleDataset: "sample-arithmetic-v1",
  provenance: null,
  evaluator: "contains",
  label: null,
  maxNewTokens: 8,
  temperature: 0,
  topK: null,
  topP: null,
  repetitionPenalty: 1,
  seed: null,
};

describe("scoreText", () => {
  it("shows a dash when there is no mean and two decimals otherwise", () => {
    expect(scoreText(null)).toBe("—");
    expect(scoreText(0)).toBe("0.00");
    expect(scoreText(0.8333)).toBe("0.83");
  });
});

describe("isEvaluationJobActive", () => {
  it("is true only while queued or running", () => {
    const job = (status: string) => ({ status }) as never;
    expect(isEvaluationJobActive(job("queued"))).toBe(true);
    expect(isEvaluationJobActive(job("running"))).toBe(true);
    expect(isEvaluationJobActive(job("completed"))).toBe(false);
    expect(isEvaluationJobActive(null)).toBe(false);
  });
});

describe("validateEvaluationRequest", () => {
  it("accepts a sample dataset", () => {
    expect(validateEvaluationRequest(base)).toEqual([]);
  });
  it("needs exactly one dataset source", () => {
    expect(validateEvaluationRequest({ ...base, sampleDataset: null })).not.toEqual([]);
    expect(validateEvaluationRequest({ ...base, dataset: "{}" })).not.toEqual([]);
  });
  it("needs name, source and licence for an uploaded dataset", () => {
    const upload = { ...base, sampleDataset: null, dataset: '{"prompt":"a","reference":"b"}' };
    expect(validateEvaluationRequest(upload)).not.toEqual([]);
    expect(validateEvaluationRequest({ ...upload, provenance: { name: "n", source: "s", licence: " " } })).not.toEqual([]);
    expect(validateEvaluationRequest({ ...upload, provenance: { name: "n", source: "s", licence: "l" } })).toEqual([]);
  });
  it("checks generation fields, evaluator and label", () => {
    expect(validateEvaluationRequest({ ...base, maxNewTokens: 0 })).not.toEqual([]);
    expect(validateEvaluationRequest({ ...base, evaluator: "" })).not.toEqual([]);
    expect(validateEvaluationRequest({ ...base, label: "=bad" })).not.toEqual([]);
  });
});
