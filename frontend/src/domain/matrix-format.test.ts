import { describe, expect, it } from "vitest";
import { agreementText, MATRIX_CAPTION, validateMatrixInput } from "./matrix-format";

describe("agreementText", () => {
  it("says identical for an exact match", () => {
    expect(agreementText({ exactMatch: true, commonPrefixTokens: 16, outputTokens: 16, referenceTokens: 16, positionAgreement: 1 })).toBe("identical to float32 (16 tokens)");
  });
  it("names the common prefix and the position agreement when output differs", () => {
    expect(agreementText({ exactMatch: false, commonPrefixTokens: 12, outputTokens: 16, referenceTokens: 16, positionAgreement: 0.75 })).toBe("same first 12 of 16 tokens; 75% of positions agree");
  });
  it("handles a zero prefix and different lengths", () => {
    expect(agreementText({ exactMatch: false, commonPrefixTokens: 0, outputTokens: 4, referenceTokens: 8, positionAgreement: 0 })).toBe("differs from the first token (4 vs 8 tokens); 0% of positions agree");
  });
});

describe("validateMatrixInput", () => {
  const ok = { prompt: "hi", maxNewTokens: 8, warmupRuns: 1, measuredRuns: 5, precisions: ["bfloat16"] };
  it("accepts a usable input", () => expect(validateMatrixInput(ok)).toBeNull());
  it("needs a prompt", () => expect(validateMatrixInput({ ...ok, prompt: "  " })).toMatch(/prompt/i));
  it("needs 1 to 4 precisions", () => {
    expect(validateMatrixInput({ ...ok, precisions: [] })).toMatch(/1 to 4/);
    expect(validateMatrixInput({ ...ok, precisions: ["a", "b", "c", "d", "e"] })).toMatch(/1 to 4/);
  });
  it("bounds the counts", () => {
    expect(validateMatrixInput({ ...ok, maxNewTokens: 0 })).toMatch(/new tokens/i);
    expect(validateMatrixInput({ ...ok, measuredRuns: 0 })).toMatch(/measured/i);
    expect(validateMatrixInput({ ...ok, measuredRuns: 201 })).toMatch(/measured/i);
    expect(validateMatrixInput({ ...ok, warmupRuns: 6 })).toMatch(/warm/i);
  });
});

it("the caption says agreement is with float32 on one prompt and is not accuracy", () => {
  expect(MATRIX_CAPTION).toMatch(/float32/);
  expect(MATRIX_CAPTION).toMatch(/one prompt/i);
  expect(MATRIX_CAPTION).toMatch(/not accuracy/i);
  expect(MATRIX_CAPTION).toMatch(/one after another/i);
});
