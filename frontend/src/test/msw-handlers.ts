import { HttpResponse, http } from "msw";

export const BASE = "http://api.test";

export const modelBody = {
  loaded: true,
  state: "ready",
  model_id: "HuggingFaceTB/SmolLM2-360M-Instruct",
  revision: "a10cc1512eabd3dde888204e902eca88bddb4951",
  control_enabled: true,
};

export const runBody = {
  request_id: "req-1",
  created_at: "2026-11-28T12:00:00.123456Z",
  kind: "generate",
  model_id: modelBody.model_id,
  revision: modelBody.revision,
  status: "completed",
  finish_reason: "length",
  error_code: null,
  prompt_tokens: 5,
  output_tokens: 3,
  config: { max_new_tokens: 3 },
  token_offsets_ns: [100, 200, 300],
  ttft_ms: 71.3,
  tpot_ms: 26.1,
  decode_tps: 38.3,
  total_ms: 462.4,
  environment: { python: "3.12.16", device: "cpu" },
  source: "live",
};

export const errorBody = (code: string, message: string, requestId = "rid-1") => ({
  error: { code, message, request_id: requestId },
});

export const okHandlers = [
  http.get(`${BASE}/v1/model`, () => HttpResponse.json(modelBody)),
  http.post(`${BASE}/v1/model/load`, () => HttpResponse.json(modelBody)),
  http.post(`${BASE}/v1/model/unload`, () => HttpResponse.json({ ...modelBody, loaded: false, state: "unloaded" })),
  http.get(`${BASE}/v1/runs`, () => HttpResponse.json({ items: [runBody], total: 1, limit: 10, offset: 0 })),
];
