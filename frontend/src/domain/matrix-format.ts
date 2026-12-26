import type { Agreement, MatrixInput } from "./matrix";

export const MATRIX_CAPTION =
  "Agreement compares each variant's output with float32 on this one prompt, token by token. It is not accuracy: a different answer is not necessarily a worse one, and an identical one on one prompt says little about other prompts. Variants are measured one after another, so a change in machine load between them shows up as a speed difference, and the interval does not cover that.";

const percent = (a: Agreement): string => `${Math.round(a.positionAgreement * 100)}% of positions agree`;

export function agreementText(a: Agreement): string {
  if (a.exactMatch) return `identical to float32 (${a.outputTokens} tokens)`;
  if (a.commonPrefixTokens === 0) {
    return `differs from the first token (${a.outputTokens} vs ${a.referenceTokens} tokens); ${percent(a)}`;
  }
  return `same first ${a.commonPrefixTokens} of ${Math.max(a.outputTokens, a.referenceTokens)} tokens; ${percent(a)}`;
}

/** A message when the input cannot be sent, or null. The API checks again. */
export function validateMatrixInput(i: MatrixInput): string | null {
  if (i.prompt.trim() === "") return "Enter a prompt.";
  if (i.precisions.length < 1 || i.precisions.length > 4) return "Choose 1 to 4 precisions besides float32.";
  if (!Number.isInteger(i.maxNewTokens) || i.maxNewTokens < 1 || i.maxNewTokens > 256) return "New tokens must be a whole number from 1 to 256.";
  if (!Number.isInteger(i.measuredRuns) || i.measuredRuns < 1 || i.measuredRuns > 200) return "Measured runs must be a whole number from 1 to 200.";
  if (!Number.isInteger(i.warmupRuns) || i.warmupRuns < 0 || i.warmupRuns > 5) return "Warm-up runs must be a whole number from 0 to 5.";
  return null;
}
