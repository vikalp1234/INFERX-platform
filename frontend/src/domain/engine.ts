export const CAPABILITY_NAMES = ["streaming", "cancellation", "seed", "top_k", "top_p", "repetition_penalty", "token_timings", "kv_cache_estimate", "batching", "quantization"] as const;
export type CapabilityName = (typeof CAPABILITY_NAMES)[number];

/** What the server's engine declares it supports. `null` elsewhere means "not reported". */
export interface EngineInfo {
  name: string;
  version: string;
  capabilities: Record<CapabilityName, boolean>;
  /** Load precisions the engine reports (empty when it reports none). */
  precisions: string[];
}

export interface SamplingControls {
  topK: number | null;
  topP: number | null;
  repetitionPenalty: number;
  seed: number | null;
}

/** Controls the request uses (seed 0 counts as used; a penalty of 1 does not) that the engine
 * lacks. An engine the server did not report claims nothing, so nothing is listed. */
export function unsupportedControls(req: SamplingControls, engine: EngineInfo | null): CapabilityName[] {
  if (engine === null) return [];
  const used: [CapabilityName, boolean][] = [
    ["top_k", req.topK !== null],
    ["top_p", req.topP !== null],
    ["repetition_penalty", req.repetitionPenalty !== 1],
    ["seed", req.seed !== null],
  ];
  return used.filter(([name, isUsed]) => isUsed && !engine.capabilities[name]).map(([name]) => name);
}

export function capabilityReason(engine: EngineInfo | null, name: CapabilityName): string | null {
  if (engine === null || engine.capabilities[name]) return null;
  return `Not supported by the ${engine.name} engine.`;
}
