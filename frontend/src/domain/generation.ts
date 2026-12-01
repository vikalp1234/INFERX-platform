import type { Metric } from "./provenance";

/** Mirrors the server's default limits. The server stays the authority; these only
 * improve messages. */
export const MAX_PROMPT_CHARS = 4000;
export const MAX_NEW_TOKENS = 256;

export interface GenerateRequest {
  prompt: string;
  maxNewTokens: number;
  temperature: number;
  topK: number | null;
  topP: number | null;
  repetitionPenalty: number;
  seed: number | null;
}

export interface GenerationMetrics {
  ttft: Metric;
  tpot: Metric;
  decodeTps: Metric;
  total: Metric;
  kvCacheBytes: Metric | null;
}

export type StreamEvent =
  | { type: "token"; index: number; text: string }
  | {
      type: "done";
      requestId: string;
      finishReason: string | null;
      promptTokens: number;
      outputTokens: number;
      metrics: GenerationMetrics;
    }
  | { type: "error"; code: string; message: string; requestId: string | null };

export const DEFAULT_GENERATE_REQUEST: GenerateRequest = {
  prompt: "",
  maxNewTokens: 32,
  temperature: 0,
  topK: null,
  topP: null,
  repetitionPenalty: 1,
  seed: null,
};

const isInt = (n: number) => Number.isInteger(n);

/** Returns human-readable problems; an empty array means the request is acceptable. */
export function validateGenerateRequest(r: GenerateRequest): string[] {
  const problems: string[] = [];
  if (r.prompt.trim().length === 0) problems.push("Prompt must not be empty.");
  if (r.prompt.length > MAX_PROMPT_CHARS) problems.push(`Prompt must be at most ${MAX_PROMPT_CHARS} characters.`);
  if (!isInt(r.maxNewTokens) || r.maxNewTokens < 1 || r.maxNewTokens > MAX_NEW_TOKENS) {
    problems.push(`max_new_tokens must be an integer from 1 to ${MAX_NEW_TOKENS}.`);
  }
  if (!Number.isFinite(r.temperature) || r.temperature < 0) problems.push("temperature must be >= 0");
  if (r.topK !== null && (!isInt(r.topK) || r.topK < 1)) problems.push("top_k must be an integer >= 1");
  if (r.topP !== null && !(r.topP > 0 && r.topP <= 1)) problems.push("top_p must be in (0, 1]");
  if (!Number.isFinite(r.repetitionPenalty) || r.repetitionPenalty <= 0) problems.push("repetition_penalty must be > 0");
  if (r.seed !== null && (!isInt(r.seed) || r.seed < 0)) problems.push("seed must be an integer >= 0");
  if (r.temperature === 0 && (r.topK !== null || r.topP !== null)) {
    problems.push("top_k/top_p require temperature > 0 (temperature 0 is greedy)");
  }
  return problems;
}
