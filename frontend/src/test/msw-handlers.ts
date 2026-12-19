import { HttpResponse, http } from "msw";

export const BASE = "http://api.test";

export const modelBody = {
  loaded: true,
  state: "ready",
  model_id: "HuggingFaceTB/SmolLM2-360M-Instruct",
  revision: "a10cc1512eabd3dde888204e902eca88bddb4951",
  control_enabled: true,
  engine: {
    name: "transformers",
    version: "5.0",
    capabilities: { streaming: true, cancellation: true, seed: true, top_k: true, top_p: true, repetition_penalty: true, token_timings: true, kv_cache_estimate: true, batching: false, quantization: false },
  },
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

export const tokenizeBody = {
  request_id: "req-tok",
  token_count: 3,
  token_ids: [10, 11, 12],
  tokens: [
    { id: 10, text: "Hello" },
    { id: 11, text: " world" },
    { id: 12, text: "\n" },
  ],
};

const pct = (n: number, v: number | null, need: number) =>
  n >= need && v !== null ? { value: v, n, required_n: need, reason: null } : { value: null, n, required_n: need, reason: "insufficient_samples" };
const summary = (n: number, v: number | null) => ({
  n,
  min: v,
  mean: v,
  median: v,
  max: v,
  percentiles: { p50: pct(n, v, 5), p95: pct(n, v, 20), p99: pct(n, v, 100) },
  outliers: null,
});

export const benchmarkBody = {
  benchmark_id: "bench-1",
  created_at: "2026-11-29T10:00:00.5Z",
  label: "baseline",
  status: "completed",
  error_code: null,
  model_id: modelBody.model_id,
  revision: modelBody.revision,
  prompt_tokens: 5,
  config: { max_new_tokens: 8, temperature: 0 },
  warmup_runs: 1,
  measured_runs: 2,
  observations: [
    { index: 0, output_tokens: 8, ttft_ms: 70.5, tpot_ms: 25.1, decode_tps: 39.8, total_ms: 250.2, token_offsets_ns: [1, 2, 3] },
    { index: 1, output_tokens: 1, ttft_ms: 72, tpot_ms: null, decode_tps: null, total_ms: 80, token_offsets_ns: [1] },
  ],
  summaries: {
    ttft_ms: summary(2, 71.25),
    tpot_ms: summary(1, 25.1),
    decode_tps: summary(1, 39.8),
    total_ms: summary(2, 165.1),
  },
  environment: { python: "3.12.16", device: "cpu" },
  limitations: ["Benchmark protocol inferx-bench-1: see docs/benchmark-protocol.md."],
  source: "live",
  protocol_version: "inferx-bench-1",
  resources: null,
  prompt_sha256: "a".repeat(64),
  prompt_chars: 24,
  percentile_method: "linear interpolation between order statistics (type 7)",
};

export const comparisonBody = {
  a: "bench-1",
  b: "bench-2",
  metrics: [
    { metric: "ttft_ms", n_a: 2, n_b: 2, mean_a: 70, mean_b: 75, delta: 5, delta_percent: 7.1428 },
    { metric: "tpot_ms", n_a: 0, n_b: 2, mean_a: null, mean_b: 20, delta: null, delta_percent: null },
  ],
  warnings: ["generation config differs"],
};

export const jobBody = {
  job_id: "job-1",
  status: "running",
  created_at: "2026-12-01T10:00:00.250Z",
  label: "baseline",
  completed_runs: 2,
  total_runs: 5,
  benchmark_id: null,
  error_code: null,
  attempts: 0,
};

export const errorBody = (code: string, message: string, requestId = "rid-1") => ({
  error: { code, message, request_id: requestId },
});

export const systemResourcesBody = {
  taken_at: "2026-12-14T09:30:00.250Z",
  process: { cpu_percent: 12.3, rss_mb: 300, threads: 4 },
  system: { cpu_count: 8, cpu_percent: 5, ram_total_mb: 16000, ram_available_mb: 800 },
  gpu: "not captured",
  provenance: "measured",
  note: "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window.",
};

export const okHandlers = [
  http.get(`${BASE}/v1/system/resources`, () => HttpResponse.json(systemResourcesBody)),
  http.get(`${BASE}/v1/model`, () => HttpResponse.json(modelBody)),
  http.post(`${BASE}/v1/model/load`, () => HttpResponse.json(modelBody)),
  http.post(`${BASE}/v1/model/unload`, () => HttpResponse.json({ ...modelBody, loaded: false, state: "unloaded" })),
  http.get(`${BASE}/v1/runs`, () => HttpResponse.json({ items: [runBody], total: 1, limit: 10, offset: 0 })),
];

export const experimentBody = {
  experiment_id: "exp-1",
  name: "sweep-1",
  question: "Context cost?",
  kind: "context_sweep",
  created_at: "2026-12-15T10:00:00.5Z",
  warmup_runs: 1,
  measured_runs: 20,
  config: { max_new_tokens: 16, temperature: 0 },
  prompt_sha256: null,
  prompt_chars: null,
  sweep_targets: [16, 64],
  sweep_filler: "synthetic filler recipe",
  sweep_filler_version: "sweep-filler-1",
};

export const experimentRunBody = {
  run_id: "run-1",
  experiment_id: "exp-1",
  created_at: "2026-12-15T10:01:00.25Z",
  finished_at: null,
  status: "running",
  error_code: null,
  points_planned: 2,
  points_done: 1,
};

export const experimentResultsBody = {
  experiment: experimentBody,
  run: { ...experimentRunBody, status: "completed", finished_at: "2026-12-15T10:02:00Z", points_done: 2 },
  points: [
    { point_index: 0, label: "16 tokens", target_prompt_tokens: 16, early_stop_runs: 0, kv_cache_estimate: { bytes: 1572864, provenance: "derived" }, benchmark: benchmarkBody },
    { point_index: 1, label: "64 tokens", target_prompt_tokens: 64, early_stop_runs: 2, kv_cache_estimate: null, benchmark: { ...benchmarkBody, benchmark_id: "bench-2" } },
  ],
  warnings: ["2 of 20 runs stopped early at point 64 tokens"],
  percentile_method: "linear interpolation between order statistics (type 7)",
};

const evalPct = (value: number | null, n: number, requiredN: number) => ({ value, n, required_n: requiredN, reason: value === null ? "insufficient_samples" : null });

export const evaluationBody = {
  evaluation_id: "ev-1",
  created_at: "2026-12-15T10:00:00.000Z",
  label: "baseline",
  status: "completed",
  error_code: null,
  model_id: "test/model",
  revision: "rev-1",
  evaluator_name: "contains",
  evaluator_version: "1",
  dataset: { name: "sample-arithmetic-v1", source: "bundled synthetic sample", licence: "project-authored", sha256: "a".repeat(64), item_count: 3 },
  config: { max_new_tokens: 8, temperature: 0 },
  items: [
    { index: 0, status: "scored", score: 1, failure_code: null, prompt_tokens: 5, output_tokens: 3, ttft_ms: 10.5, total_ms: 40, output_sha256: "b".repeat(64) },
    { index: 1, status: "scored", score: 0, failure_code: null, prompt_tokens: 5, output_tokens: 3, ttft_ms: 11, total_ms: 41, output_sha256: "c".repeat(64) },
    { index: 2, status: "failed", score: null, failure_code: "inference_failed", prompt_tokens: null, output_tokens: null, ttft_ms: null, total_ms: null, output_sha256: null },
  ],
  summary: {
    n_items: 3,
    n_scored: 2,
    n_failed: 1,
    n_not_run: 0,
    score_mean: 0.5,
    pass_rate: 0.5,
    ttft_ms: { p50: evalPct(null, 2, 5), p95: evalPct(null, 2, 20), p99: evalPct(null, 2, 100) },
    total_ms: { p50: evalPct(null, 2, 5), p95: evalPct(null, 2, 20), p99: evalPct(null, 2, 100) },
    ttft_ms_mean: 10.75,
    total_ms_mean: 40.5,
    complete: true,
    percentile_method: "linear interpolation between order statistics (type 7)",
  },
  environment: { engine: "fake" },
  limitations: ["A score is this evaluator on this dataset."],
  protocol_version: "inferx-eval-1",
};

export const evaluationJobBody = {
  job_id: "ejob-1",
  status: "running",
  created_at: "2026-12-15T10:00:00.250Z",
  label: "baseline",
  completed_items: 2,
  total_items: 20,
  evaluation_id: null,
  error_code: null,
};

export const evaluationComparisonBody = {
  a: "ev-1",
  b: "ev-2",
  metrics: [{ metric: "score", n_a: 2, n_b: 3, mean_a: 0.5, mean_b: 1, delta: 0.5, delta_percent: 100 }],
  warnings: ["generation config differs"],
};

export const observabilitySummaryBody = {
  started_at: "2026-12-16T08:00:00.500Z",
  uptime_s: 125.5,
  counters: [
    { name: "http_requests_total", labels: { route: "/health", method: "GET", status_class: "2xx" }, value: 7 },
    { name: "http_requests_total", labels: { route: "/v1/runs/{request_id}", method: "GET", status_class: "4xx" }, value: 1 },
  ],
  gauges: [{ name: "queue_waiting", labels: {}, value: 0 }],
  histograms: [
    {
      name: "ttft_ms",
      labels: { kind: "generate" },
      count: 6,
      sum: 300,
      buckets: [
        { le: 50, count: 5 },
        { le: 100, count: 6 },
      ],
      p50: { value: 50, n: 6, required_n: 5, reason: null },
      p95: { value: null, n: 6, required_n: 20, reason: "insufficient_samples" },
      p99: { value: null, n: 6, required_n: 100, reason: "insufficient_samples" },
      method: "histogram_bucket_upper_bound",
    },
  ],
  internal_errors: 0,
};

export const failureEventsBody = {
  items: [
    { time: "2026-12-16T08:01:00.250Z", request_id: "rid-1", route: "/v1/runs/{request_id}", method: "GET", status: 404, error_code: "run_not_found", duration_ms: 1.5 },
    { time: "2026-12-16T08:00:30Z", request_id: "rid-0", route: "unmatched", method: "GET", status: 404, error_code: null, duration_ms: 0.4 },
  ],
  dropped: 3,
  capacity: 200,
};
