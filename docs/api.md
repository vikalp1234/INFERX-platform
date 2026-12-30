# INFERX HTTP API (v0.3.0 + v1.0.0 Plan A and B additions)

> **Trust boundary.** There is **no authentication** by default ([API keys](#api-keys-v330-off-by-default) are optional since v3.3.0). Run the API on loopback or a trusted network only (default bind `127.0.0.1`). Do not expose it to the public internet. Identity and tenant isolation arrive in later releases (v3.3 / v4.0). The API is not production-ready.

Start (from `backend/`): `INFERX_AUTOLOAD_MODEL=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` (needs `uv sync --extra ml`). Without autoload the model is not loaded and the POST routes return `409 model_not_loaded`.

The model is the configured, pinned one (`INFERX_MODEL_ID` / `INFERX_MODEL_REVISION`). **No request can choose a model.**

## API keys (v3.3.0, off by default)

With `INFERX_API_KEY_AUTH=true` every route except `GET /health` and the worker routes needs `Authorization: Bearer <key>`, including unknown paths and `/docs`. Keys are made with `python -m app.bootstrap.keys_cli`, never over HTTP. Any valid key can use every route.

| Status | Code | When |
|---|---|---|
| 401 | `unauthorized` | Key missing, malformed, unknown, expired or revoked (same answer for all); carries `WWW-Authenticate: Bearer` |
| 429 | `rate_limited` | The key passed `INFERX_API_KEY_REQUESTS_PER_MINUTE`; `Retry-After` gives the seconds to wait |
| 503 | `persistence_unavailable` | The key store cannot be read |

## Routes

| Route | Purpose |
|---|---|
| `GET /health` | Process liveness only; never checks the model |
| `GET /v1/model` | `{"loaded": bool, "state": str, "model_id": str, "revision": str, "control_enabled": bool}` (`control_enabled` mirrors `INFERX_MODEL_CONTROL_ENABLED`; the load/unload responses carry the same shape); `state` ∈ unloaded, loading, ready, busy, unloading, error; since v2.1.0 also `"engine": {"name", "version", "capabilities": {<ten booleans>}, "precisions": [...]}` (see [Engines and capabilities](#engines-and-capabilities-v210)) |
| `POST /v1/model/load` | Load the configured pinned model (idempotent). **403 `control_disabled` unless `INFERX_MODEL_CONTROL_ENABLED=true`** |
| `POST /v1/model/unload` | Unload (idempotent). Refused with 409 `model_busy` while any inference runs. Same 403 default |
| `GET /v1/runs` | Run history, newest first: `?limit=1..100` (default 20), `?offset>=0`, `?status=completed\|failed\|cancelled` → `{items, total, limit, offset}` |
| `GET /v1/runs/{request_id}` | One persisted run (config, environment snapshot, raw per-token offsets, metrics; **no prompt or response text**) |
| `DELETE /v1/runs/{request_id}` | 204, or 404 `run_not_found` |
| `POST /v1/benchmarks` | Run a **basic benchmark** (see below); synchronous; returns the stored record |
| `GET /v1/benchmarks` | History, newest first: `?limit=1..100` (default 20), `?offset>=0` → `{items, total, limit, offset}` |
| `GET /v1/benchmarks/compare?a=&b=` | Compare two records by mean per metric, with comparability `warnings`, including when output token counts differ |
| `PUT /v1/benchmarks/baselines/{name}` | Save (or replace) a named baseline: body `{benchmark_id}`; the record must exist (404 `benchmark_not_found`) and be `completed` (422 `benchmark_not_completed`); name `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` (else 422 `invalid_request`); at most 100 baselines (429 `overloaded`) → `{name, benchmark_id, created_at}` |
| `GET /v1/benchmarks/baselines` | `{items: [{name, benchmark_id, created_at}]}`, newest first; a baseline whose record was deleted is removed when read |
| `GET /v1/benchmarks/baselines/{name}` / `DELETE` | One baseline, or 204; 404 `baseline_not_found` |
| `GET /v1/benchmarks/regression?baseline=&candidate=&tolerance_percent=5` | Regression verdict per metric for a record against a named baseline (see below); 404 `baseline_not_found` or `benchmark_not_found`; `tolerance_percent` 0 to 100; there is no `total_ms` verdict (and a warning says why) unless every run of both records produced the same number of tokens |
| `GET /v1/benchmarks/cost?benchmark_id=&hourly_price=&currency=` | Cost estimate for a completed record from a price you supply (see below); `hourly_price` > 0 and at most 1,000,000, `currency` three capital letters |
| `POST /v1/benchmarks/matrix` | Start a precision matrix (202): body `{prompt, max_new_tokens, warmup_runs, measured_runs, label?, precisions: [...]}`; 1 to 4 of `checkpoint`, `bfloat16`, `float16`, `int8_dynamic` (float32 is always run first as the reference); greedy decoding only (any sampling field is 422); 422 `matrix_unavailable` unless benchmark jobs run in a worker process; 429 `overloaded` while any job runs; 409 `matrix_limit_reached` when 50 matrices are stored (see [Precision matrix](#precision-matrix-v321)) |
| `GET /v1/benchmarks/matrix` / `GET /v1/benchmarks/matrix/{id}` | List (newest first, at most 50) or one matrix; the single-matrix response adds a `speed` verdict list per completed variant; 404 `matrix_not_found` |
| `POST /v1/benchmarks/matrix/{id}/cancel` | Stop after the current variant; finished variants are kept |
| `DELETE /v1/benchmarks/matrix/{id}` | 204; 409 `matrix_running` while it is measuring; 404 `matrix_not_found`. The variants' benchmark records are kept |
| `GET /v1/benchmarks/{id}` | One record (raw observations, summaries, config, environment, limitations) |
| `GET /v1/benchmarks/{id}/export?format=csv\|json` | CSV (one row per observation, numbers and the ID only) or the full JSON record |
| `DELETE /v1/benchmarks/{id}` | 204, or 404 `benchmark_not_found` |
| `GET /v1/system/resources` | Point-in-time process and machine resources (see below) |
| `POST /v1/experiments`, `GET /v1/experiments`, `GET\|DELETE /v1/experiments/{id}` | Saved experiment definitions (see [Experiments](#experiments-v200-plan-c)) |
| `POST\|GET /v1/experiments/{id}/runs`, `GET /v1/experiment-runs?status=running`, `GET /v1/experiment-runs/{run_id}`, `POST /v1/experiment-runs/{run_id}/cancel` | Start, list, poll and cancel experiment runs |
| `GET /v1/experiments/{id}/results`, `GET /v1/experiments/{id}/report?format=md\|html` | Per-point results and methodology-first reports |
| `POST /v1/tokenize` | `{"prompt": str}` → `{"request_id", "token_count", "token_ids", "tokens": [{"id", "text"}]}` (`tokens[i].id == token_ids[i]`; the pieces are the decoded text of each token id, returned only to the caller and never logged or stored; a piece may be a partial byte sequence for multi-byte characters) |
| `POST /v1/generate` | Blocking generation, JSON response |
| `POST /v1/generate/stream` | Same request, Server-Sent Events response |

### Generate request

```json
{"prompt": "The capital of France is", "max_new_tokens": 16,
 "temperature": 0.8, "top_k": 40, "top_p": 0.9, "repetition_penalty": 1.0, "seed": 7}
```

Unknown fields are rejected. Sampling rules are those of `GenerationConfig` ([inference mechanics](inference-mechanics.md)): `temperature` 0 is greedy and cannot be combined with `top_k`/`top_p`.

### Generate response

`{"request_id", "text", "finish_reason", "prompt_tokens", "output_tokens", "metrics"}`. `finish_reason` is `stop` (end-of-sequence), `length` (`max_new_tokens` reached) or `cancelled`. `metrics` has a `value` and `provenance` per entry (`measured` or `derived_from_model_config`); TPOT and decode TPS are `null` for one output token.

## System resources (v2.0.0 Plan B)

`GET /v1/system/resources` returns `{"taken_at": "<ISO UTC>", "process": {"cpu_percent": <float>, "rss_mb": <float>, "threads": <int>}, "system": {"cpu_count": <int>, "cpu_percent": <float>, "ram_total_mb": <float>, "ram_available_mb": <float>}, "gpu": "not captured", "provenance": "measured", "note": "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window."}`. The server reads twice 0.1 s apart (calls are serialised) so the CPU percentages are real. If the machine cannot be read the response is 503 `resources_unavailable`. No prompt or generated text is involved.

## Basic benchmarks (v1.0.0 Plan B)

`POST /v1/benchmarks` takes the generate fields (`prompt`, `max_new_tokens`, `temperature`, `top_k`, `top_p`, `repetition_penalty`, `seed`) plus `warmup_runs` (0..5, default 1), `measured_runs` (1..200, default 5) and an optional `label` (`^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$`).

- **Synchronous.** The request stays open for `warmup_runs + measured_runs` generations and holds the only inference slot and the model's `busy` state for the whole run, so the model cannot be unloaded mid-benchmark and a concurrent benchmark or generate gets 429 (or waits, per the gate settings). Asynchronous benchmark jobs are a v2.0.0 item.
- **Failure part-way:** the record is stored with `status: "failed"`, the `error_code` and the observations completed so far, and returned with HTTP 200. A model that is not loaded at the start returns 409 `model_not_loaded` and stores nothing.
- **Cancelled:** a record with `status: "cancelled"` holds the observations gathered before the cancel (see the background jobs below); compare warns that it is incomplete.
- **Background jobs (v1.1.0):** `POST /v1/benchmarks/jobs` (same body as `POST /v1/benchmarks`) returns **202** `{job_id, status, created_at, label, completed_runs, total_runs, benchmark_id, error_code, attempts}` immediately; `GET /v1/benchmarks/jobs` lists recent jobs (newest first), `GET /v1/benchmarks/jobs/{job_id}` polls, `POST /v1/benchmarks/jobs/{job_id}/cancel` cancels. Status is `queued`, `running`, `completed`, `failed` or `cancelled`; when finished, `benchmark_id` points at the stored record. One job at a time (a second start is 429 `overloaded`); validation errors are 422 before anything starts; an unknown or evicted job is 404 `benchmark_job_not_found`. Cancellation is cooperative: it takes effect after the **current generation finishes** (at most `max_new_tokens` tokens), and the partial record is stored as `cancelled`. Live jobs are held in memory (20 finished jobs kept); their status is also stored in the database, so a job a restart cut short reads `failed` with `error_code: "interrupted"` and an old job can still be fetched (never any prompt text).
  - **Worker process (v2.3.0):** by default the job measures in a child process (`INFERX_BENCHMARK_EXECUTION=process`; `inline` restores the in-API thread). `attempts` is how many worker attempts have started (0 for an inline job). A worker that exits without a result (`worker_crashed`) or sends no heartbeat for `INFERX_WORKER_HEARTBEAT_TIMEOUT_S` (`worker_timeout`) is retried once from zero, up to `INFERX_WORKER_MAX_ATTEMPTS` attempts in all; a job running past `INFERX_WORKER_JOB_TIMEOUT_S` fails `worker_timeout` without a retry. A model or generation error is not retried. A failed attempt stores no record, so a job yields at most one benchmark record. The API keeps the request gate and the model busy while the worker runs, so live requests wait or get 429 and the model cannot be unloaded. The worker loads its own copy of the model, so model memory is roughly doubled while a job runs. Settings: `INFERX_WORKER_HEARTBEAT_S` (default 2), `INFERX_WORKER_HEARTBEAT_TIMEOUT_S` (30, must exceed the interval), `INFERX_WORKER_JOB_TIMEOUT_S` (1800), `INFERX_WORKER_MAX_ATTEMPTS` (2, 1 to 5). Only benchmark **jobs** use the worker: `POST /v1/benchmarks`, experiment runs and evaluation jobs still run inside the API process, so a native crash there can still end it. Cancel is passed to the worker; one that has not stopped after `INFERX_SHUTDOWN_GRACE_S` is killed and the job reads `cancelled` with no record.

- **What is stored:** config, `prompt_tokens`, environment snapshot, raw per-token offsets of every measured run, and the fixed `limitations` list. **No prompt or generated text.**
- **Summaries** (`summaries[metric]`, metrics `ttft_ms`, `tpot_ms`, `decode_tps`, `total_ms`) are `n`, `min`, `mean`, `median`, `max` over non-null values, plus (v2.0.0) `percentiles: {p50, p95, p99}` each `{value, n, required_n, reason}` and `outliers` (count outside 1.5×IQR, `null` below 8 samples; never removed). A percentile is `null` with `reason: "insufficient_samples"` until n reaches 5 / 20 / 100 respectively; it is never guessed. The record carries `percentile_method` ("linear interpolation between order statistics (type 7)"). A one-token run has `null` TPOT and decode TPS. See [the benchmark protocol](benchmark-protocol.md).
- **Protocol fields (v2.0.0):** `protocol_version` (`"inferx-bench-1"`, `null` for legacy v1.x records), `prompt_sha256` and `prompt_chars` (identity of the prompt; the text is never stored or returned). `measured_runs` is 1..200 (was 1..20).
- **Compare** reports `mean_a`, `mean_b`, `delta` (b − a) and `delta_percent` (`null` when the baseline mean is missing or 0) and never claims significance. `warnings` lists, with fixed texts, any difference in protocol version ("protocol version differs between the two benchmarks"), prompt hash ("prompt differs between the two benchmarks (hash)", only when both hashes exist), model, revision, prompt token count, generation config, environment or requested run count; failed records; and fewer than 3 observations.
- **Regression** (v3.2.0) returns `{baseline_name, baseline_id, candidate_id, tolerance_percent, method, confidence, resamples, comparable, reasons, warnings, metrics}`. `method` is "bootstrap difference of medians, percentile interval" (`confidence` 0.95, `resamples` 2000, fixed seed, so the same records always give the same answer). Each metric (`ttft_ms`, `tpot_ms`, `total_ms`: lower is better; `decode_tps`: higher is better) has `n_baseline`, `n_candidate`, `median_baseline`, `median_candidate`, `difference` (candidate − baseline), `difference_percent` (`null` when the baseline median is 0), `interval_low`, `interval_high` and `verdict`: `regression`, `improvement`, `no_detectable_change` or `insufficient_data` (fewer than 5 non-null values on a side; the numbers are then `null`). A regression or improvement needs the whole interval on one side of 0 **and** a difference of at least `tolerance_percent`. When the records differ in model, revision, prompt hash (or either lacks one), generation config or prompt token count, or either did not complete, `comparable` is `false`, `reasons` says why (fixed texts) and `metrics` is empty. Differences in environment are `warnings` only.
- **Cost** returns `{benchmark_id, estimate: true, hourly_price, currency, n_observations, mean_decode_tps, mean_total_ms, cost_per_million_output_tokens, cost_per_request, assumptions, environment}`. `cost_per_million_output_tokens = hourly_price / (mean_decode_tps × 3600) × 1,000,000` (`null` when no observation has a decode rate); `cost_per_request = hourly_price × mean_total_ms / 3,600,000`. INFERX has no price list: the price and the currency label are yours. It is an estimate under the listed `assumptions` and describes only the hardware in `environment`.
- **Resources** (`inferx-bench-2`): `resources` is an object `{interval_ms, samples, process_cpu_percent_mean, process_cpu_percent_max, process_rss_mb_start, process_rss_mb_max, process_rss_mb_end, system_cpu_percent_mean, system_ram_total_mb, system_ram_available_mb_min, cpu_count, gpu, error}` (MB and percentages rounded to 0.1 in the response) sampled during the measured runs, or `null` (sampling off, or a record from an earlier protocol version). `gpu` is always `"not captured"`. Process CPU is percent of one core and can exceed 100. See [the benchmark protocol](benchmark-protocol.md).
- **CSV** columns: `benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms` (empty cell for `null`). The label and all other text are JSON-only.
- This is **not a benchmark protocol**: single process, sequential runs, adapter-observed timings (include tokenization, exclude queue wait).

## Experiments (v2.0.0 Plan C)

An **experiment** is a saved question plus a protocol: either `repeat` (one prompt measured repeatedly) or `context_sweep` (the same measurement at several prompt lengths). A **run** executes the experiment's points sequentially in the background; each point is an ordinary `inferx-bench-2` benchmark record tagged with `experiment_id`, `experiment_run_id`, `point_index`, `point_label` and (sweeps) `kv_cache_estimate_bytes`; these fields are `null` for ordinary benchmarks. See [the benchmark protocol](benchmark-protocol.md#experiments).

- **`POST /v1/experiments`** (201): `{name, question, kind, prompt?, sweep_targets?, warmup_runs=1, measured_runs=20, max_new_tokens?, temperature=0, top_k?, top_p?, repetition_penalty=1, seed?}`. `name` matches `[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}`; `question` is 1..500 characters. `repeat` requires `prompt` (hashed and **discarded**; the response has `prompt_sha256` and `prompt_chars`, never the text); `context_sweep` forbids it and takes 1..7 distinct `sweep_targets` from `[16, 32, 64, 128, 256, 512, 768]` (returned sorted), must be greedy, and defaults `max_new_tokens` to 16 (repeat: 64). The response also has `sweep_filler` and `sweep_filler_version` (the recipe). Validation failures are 422 `invalid_request`.
- **`GET /v1/experiments`** (`?limit=1..100`, `?offset`) → `{items, total, limit, offset}`; **`GET /v1/experiments/{id}`**; **`DELETE /v1/experiments/{id}`** (204) deletes the experiment, its run rows **and the benchmark records its points produced**; ordinary benchmarks are never touched. 409 `experiment_running` while a run is active.
- **`POST /v1/experiments/{id}/runs`** (202) body `{"prompt": "..."}` for `repeat` (verified against the stored hash, else 422 `prompt_hash_mismatch`) and `{}` for `context_sweep` (sweep prompts are rebuilt from the recipe with the loaded model's tokenizer, so the model must be loaded: 409 `model_not_loaded`; a repeat run only checks the hash at start, so an unloaded model shows up as a run that ends `failed` with `model_not_loaded`; a sweep prompt longer than `INFERX_MAX_PROMPT_CHARS` is 422 before anything starts). Returns `{run_id, experiment_id, created_at, finished_at, status, error_code, points_planned, points_done}`. Status is `running`, `completed`, `failed` or `cancelled`. **One run at a time across experiment runs and benchmark jobs** (429 `overloaded`).
- **`GET /v1/experiment-runs?status=running`** returns `{items}` with the run executing in this process (empty when idle) so a reloaded page can re-adopt it; `status` is required and only `running` is accepted (otherwise 422 `invalid_request`).
- **`GET /v1/experiments/{id}/runs`**, **`GET /v1/experiment-runs/{run_id}`**, **`POST /v1/experiment-runs/{run_id}/cancel`**. Cancellation is cooperative (after the current generation); the interrupted point's partial record is stored as `cancelled` and later points do not run. A failed point stops the run (`failed`, with its error code) and keeps earlier points. `points_done` counts completed points. A run left `running` by a crash or restart becomes `failed` with `error_code: "interrupted"` at the next start.
- **`GET /v1/experiments/{id}/results?run_id=`** (default: the latest run): `{experiment, run, points[], warnings[], percentile_method}`. Each point is `{point_index, label, target_prompt_tokens, early_stop_runs, kv_cache_estimate: {bytes, provenance: "derived"} | null, benchmark}` where `benchmark` is the full benchmark response (observations, summaries with percentiles, resources). `early_stop_runs` counts observations with fewer than `max_new_tokens` output tokens. `warnings` are fixed texts (failed or cancelled point, fewer than 3 observations, early stops, observed prompt tokens different from the target, and environment, protocol version or model revision differing between the points or from the previous run of the same experiment). Nothing in the response ranks points or claims significance.
- **`GET /v1/experiments/{id}/report?format=md|html&run_id=`**: a methodology-first report as a download (`Content-Disposition: attachment; filename="experiment-<id>.md|.html"`; `text/markdown` or `text/html`, both UTF-8, `X-Content-Type-Options: nosniff`; the HTML also sends `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`). The HTML is a single self-contained document (inline CSS, no scripts, no external resources) with every dynamic string escaped. Another `format` is 422.

## Engines and capabilities (v2.1.0)

The engine is chosen by configuration (`INFERX_ENGINE`, default `transformers`, the only registered engine), never by a request. `GET /v1/model` reports its `name`, `version` and ten capability flags, in this order: `streaming`, `cancellation`, `seed`, `top_k`, `top_p`, `repetition_penalty`, `token_timings`, `kv_cache_estimate`, `batching`, `quantization`. A flag is `true` only if the engine genuinely supports it; nothing is emulated.

A request that **uses** a control the engine lacks gets `422 unsupported_capability` before any work starts (before the request queue, so it never waits): `top_k`, `top_p`, `seed` count as used when not null (`seed: 0` is used), `repetition_penalty` when not 1.0. `/v1/generate/stream` also needs `streaming`; benchmarks, benchmark jobs and experiment runs need `token_timings` (sweeps also `kv_cache_estimate`). `temperature`, `max_new_tokens` and greedy decoding are baseline for every engine. New benchmarks, runs and reports record `engine` and `engine_version` in their environment (older records lack them). The `transformers` engine supports everything except `batching`; `quantization` means INT8 dynamic quantization on CPU (v3.2.1), and `engine.precisions` lists the load precisions it reports. The server loads its own model, and measures ordinary benchmark jobs in a worker process, in `INFERX_MODEL_PRECISION` (default `checkpoint`).

## Evaluation (v2.2.0)

Protocol and meaning of scores: [evaluation-protocol.md](evaluation-protocol.md). All routes are for local or trusted use ([API keys](#api-keys-v330-off-by-default) are off by default).

| Route | Purpose |
|---|---|
| `GET /v1/evaluators` | `{items: [{name, version, limitations}]}` |
| `GET /v1/evaluations/samples` | bundled sample datasets with provenance and SHA-256 |
| `POST /v1/evaluations/jobs` | start a background evaluation (202). Body: exactly one of `dataset` (JSON Lines text) or `sample_dataset`; `provenance {name, source, licence}` required with `dataset`; `evaluator`; `label`; the generation fields (`max_new_tokens`, `temperature`, `top_k`, `top_p`, `repetition_penalty`, `seed`) |
| `GET /v1/evaluations/jobs`, `GET /v1/evaluations/jobs/{job_id}`, `POST /v1/evaluations/jobs/{job_id}/cancel` | list, poll (counts and `evaluation_id` once finished, never text), cancel (idempotent) |
| `GET /v1/evaluations?limit=&offset=`, `GET /v1/evaluations/{id}` | history and one record (scores, counts, timings, hashes; no text) |
| `GET /v1/evaluations/compare?a=&b=` | means and deltas with warnings |
| `GET /v1/evaluations/{id}/export?format=json\|md` | manifest, summary and items; no prompt, reference or output text |

Errors: `422 invalid_dataset` (malformed dataset; message has a line number and fixed text, never content), `422 invalid_request` (unknown evaluator, bad config), `422 evaluations_not_comparable` (different dataset or evaluator version, or an incomplete record), `404 evaluation_not_found`, `404 evaluation_job_not_found`, plus the usual `unsupported_capability` and `429 overloaded` (one job of any kind at a time). The body cap for `POST /v1/evaluations/jobs` is `2 x INFERX_EVAL_MAX_DATASET_BYTES + 65536` (413 `payload_too_large` above it); every other route keeps `INFERX_MAX_BODY_BYTES`. Settings: `INFERX_EVAL_MAX_ITEMS` (100) and `INFERX_EVAL_MAX_DATASET_BYTES` (1048576).

## Observability (v2.2.1)

Process-local metrics for local or trusted use ([API keys](#api-keys-v330-off-by-default) are off by default). Everything resets when the server restarts and is not persisted. Nothing here contains a prompt, dataset, reference or generated text: only counts, timings and closed or templated labels. Design: [architecture](architecture/v2.2.1-observability.md).

| Route | Purpose |
|---|---|
| `GET /v1/observability/summary` | `{started_at, uptime_s, counters: [{name, labels, value}], gauges: [...], histograms: [{name, labels, count, sum, buckets: [{le, count}], p50, p95, p99, method}], internal_errors}` |
| `GET /v1/observability/events?limit=` | `{items: [{time, request_id, route, method, status, error_code, duration_ms}], dropped, capacity}`, newest first. `limit` is 1 to 200 (default 50); anything else is `422 invalid_request` |

Both routes are read-only (other methods give 405). A request is counted when it finishes, so a summary call is not in its own answer.

Quantile rule: `p50`, `p95` and `p99` are `{value, n, required_n, reason}`. `value` is the **upper bound of the histogram bucket that holds the quantile** (an upper estimate, not an exact value); `method` is `histogram_bucket_upper_bound`. It is reported only once there are at least 5, 20 and 100 samples; before that `value` is `null` with `reason: "insufficient_samples"`; a value above the largest bucket is `null` with `reason: "above_range"`. Bucket bounds are milliseconds (1 ... 600000) for timings and 1 ... 512 for `output_tokens`.

Catalogue: counters `http_requests_total{route,method,status_class}` (`status_class` is `2xx|3xx|4xx|5xx|aborted`), `requests_rejected_total{reason}`, `model_op_failures_total{op,outcome}`, `inference_total{kind,outcome,error_code}` (`kind` is `generate|stream|benchmark_run|evaluation_item`; `error_code` is `none` unless the outcome is `failed`), `jobs_total{kind,status}`; gauges `queue_waiting`, `queue_running`; histograms `http_request_duration_ms{route}`, `queue_wait_ms`, `model_load_ms`, `model_unload_ms`, `ttft_ms{kind}`, `total_ms{kind}`, `output_tokens{kind}`. `route` is the matched route template (for example `/v1/runs/{request_id}`) or the literal `unmatched`, never the raw path. A label value outside its allowed set, or beyond 64 distinct `route` or `error_code` values, is stored as `other`. A streamed request is timed to the end of the stream; a client that disconnects first is `aborted`, not an error; an error event inside a stream (HTTP 200) is one failure event with its `error_code`. The server configures JSON logging on stderr at startup (level `INFERX_LOG_LEVEL`), and each request logs one `http_request` line with `route`, `method`, `status`, `duration_ms` and `request_id` (WARNING for 5xx).

Setting: `INFERX_EVENT_BUFFER_SIZE` (default 200, valid 10 to 2000; outside that the server does not start). `dropped` counts events evicted since start.

## Benchmark workers (v2.3.2)

With `INFERX_BENCHMARK_EXECUTION=remote` benchmark jobs run on standalone workers (see [worker-operations.md](worker-operations.md)). `POST /v1/benchmarks/jobs` is then 503 `worker_unavailable` when no worker is connected and idle; the jobs routes are otherwise unchanged (`attempts` counts claims). The records carry `execution: remote_worker` and `worker: <name>` in `environment`.

**Public, read-only:**
- `GET /v1/workers` returns `{items: [...]}`; `GET /v1/workers/{worker_id}` returns one item (404 `worker_not_found`). An item has `worker_id`, `name`, `state` (`idle|busy|draining|lost`), `engine`, `engine_version`, `model_id`, `revision`, `started_at`, `last_contact_age_s`, `current_attempt_id`, `jobs_completed`, `jobs_failed`, `last_error_code`. No prompt, token or address. The list is in memory and empty outside `remote` mode.

**Internal (worker to API; only mounted in `remote` mode; not in the OpenAPI document; may change without notice).** Every request needs `Authorization: Bearer <INFERX_WORKER_TOKEN>`; otherwise 401 `unauthorized_worker` (the same answer for a missing and a wrong token). Under `/v1/internal/workers`: `POST /register` (name, engine, engine version, model and revision; 409 `model_mismatch` if they differ from the API's; 429 when 16 workers are registered), `POST /{id}/claim` (long poll up to `INFERX_WORKER_CLAIM_WAIT_S`; 204 or the task, which is the only place a prompt leaves the API), `POST /{id}/attempts/{attempt}/heartbeat` (reply `{cancel}`), `.../result` (the record; body cap 4 MiB on this route only; 422 `invalid_worker_message` when it disagrees with the task; the API assigns the record's ID and time), `.../error` (a stable code), `.../release`, `POST /{id}/drain`, `POST /{id}/deregister`. A report for an attempt that is no longer current is 409 `stale_attempt`; an unknown worker is 404 `worker_not_found`.

## Streaming (SSE)

`Content-Type: text/event-stream`. Events:

```text
event: token
data: {"index":0,"text":" Paris"}

event: done
data: {"request_id":"…","finish_reason":"stop","prompt_tokens":5,"output_tokens":8,"metrics":{…}}
```

Rules: zero or more `token` events, then **exactly one** terminal event, `done` or `error` (the error envelope body), and nothing after it. `index` counts text deltas, not tokens, and a multi-byte character is never split across deltas. Failures before streaming starts (validation, model not loaded, overload) are ordinary JSON errors with the status codes below, not SSE.

## Errors

Always `{"error": {"code", "message", "request_id"}}`; `request_id` equals the `X-Request-ID` response header. Messages never echo prompt text.

| Status | `code` | When |
|---|---|---|
| 422 | `unsupported_capability` | the request uses a control the configured engine does not support (for example `this engine does not support: top_k, seed`); nothing starts and nothing is stored (see [Engines and capabilities](#engines-and-capabilities-v210)) |
| 422 | `invalid_request` | schema or domain validation (unknown field, bad type, empty or too long prompt, `max_new_tokens` over limit, contradictory sampling) |
| 413 | `payload_too_large` | body over `INFERX_MAX_BODY_BYTES` |
| 409 | `model_not_loaded` | model not loaded (state `unloaded` or `error`) |
| 409 | `model_loading` | model is loading or unloading |
| 409 | `model_busy` | load/unload requested while inference is running |
| 403 | `control_disabled` | load/unload while model control is disabled (default) |
| 500 | `model_load_failed` | the model could not be loaded (state becomes `error`; retry is allowed) |
| 404 | `run_not_found` | unknown run request ID |
| 503 | `resources_unavailable` | `GET /v1/system/resources` could not read the machine |
| 404 | `benchmark_not_found` | unknown benchmark ID (also for either ID of a comparison) |
| 404 | `experiment_not_found` / `experiment_run_not_found` | unknown experiment or run ID (also a `run_id` that belongs to another experiment, or an experiment with no runs when asking for results or a report) |
| 422 | `prompt_hash_mismatch` | the prompt sent to start a repeat run is not the one the experiment was defined with (nothing starts) |
| 409 | `experiment_running` | deleting an experiment that has an active run |
| 503 | `persistence_unavailable` | the run store failed; inference itself is unaffected |
| 504 | `model_load_timeout` / `model_unload_timeout` | load or unload exceeded `INFERX_MODEL_LOAD_TIMEOUT_S` (600) / `INFERX_MODEL_UNLOAD_TIMEOUT_S` (60); the state becomes `error`. The abandoned call cannot be killed; a load that finishes late is unloaded again |
| 429 | `overloaded` | all slots busy and the waiting room is full (`Retry-After: 1`); inside an already-started stream a wait timeout becomes an `error` event with this code |
| 500 | `inference_failed` | runtime failure during generation |
| 500 | `internal_error` | anything unexpected |
| 503 | `worker_unavailable` | remote mode and no benchmark worker is connected and idle (job start), or none came back in time for a retry (job error code) |
| 404 | `worker_not_found` | unknown or forgotten worker ID |
| 401 | `unauthorized_worker` | internal worker routes without a valid worker token |
| 409 | `model_mismatch` / `stale_attempt` | worker registers with another model or revision / reports for an attempt that is no longer current |
| 422 | `invalid_worker_message` | a worker's result disagrees with its task or is malformed (nothing is stored) |
| 404 / 405 | `not_found` / `method_not_allowed` | unknown route / method |

## Request IDs

Every response has `X-Request-ID`. A client-supplied value is used only if it matches `^[A-Za-z0-9._-]{1,64}$`; otherwise a new 32-hex ID is generated. Logs carry the ID; they never carry prompts or generated text.

## Limits and concurrency

| Setting | Default | Meaning |
|---|---|---|
| `INFERX_MAX_PROMPT_CHARS` | 4000 | prompt length |
| `INFERX_MAX_NEW_TOKENS` | 256 | per-request output cap |
| `INFERX_MAX_BODY_BYTES` | 65536 | request body size |
| `INFERX_RESOURCE_SAMPLE_INTERVAL_MS` | 200 | resource sampling interval during benchmark measured runs; `0` = off, otherwise 50-5000 |
| `INFERX_MAX_CONCURRENT_REQUESTS` | 1 | requests running at once |
| `INFERX_MAX_WAITING_REQUESTS` | 4 | requests allowed to wait for a slot |
| `INFERX_QUEUE_WAIT_TIMEOUT_S` | 30 | longest wait for a slot |

These bounds apply per process.

## Request lifecycle

```mermaid
stateDiagram-v2
  [*] --> rejected: waiting room full (429, owner: RequestGate)
  [*] --> queued: no free slot
  [*] --> running: slot free
  queued --> running: slot released by another request
  queued --> rejected: wait timeout (overloaded)
  running --> completed: finish_reason stop or length
  running --> failed: InferenceFailedError (error event / 500)
  running --> cancelled: client disconnect (owner: stream route)
  completed --> [*]
  failed --> [*]
  cancelled --> [*]
  rejected --> [*]
```

A disconnect cancels generation at the next token and frees the slot. A request still waiting for a slot notices a disconnect only when its wait ends (at most `INFERX_QUEUE_WAIT_TIMEOUT_S`).

## Model lifecycle

See [the v1.0.0 Plan A architecture notes](architecture/v1.0.0-backend-lifecycle-persistence.md) for the state diagram. `busy` means at least one inference (generate or stream) is running; it returns to `ready` when the last one ends, including on failure, cancellation and client disconnect. A failed load leaves the state `error`; a new `load` retries. Load/unload timeouts are not implemented yet (v1.1.x).

## Not supported yet

User accounts and roles, per-user rate limits, load/unload timeouts, cancel-by-ID, stop sequences, chat templates, prompt/response retention (never stored), benchmarks (next v1.0.0 plan).

## Shutdown behavior (v1.1.0)

Run the server with `uvicorn app.main:app --timeout-graceful-shutdown 10`: uvicorn only runs the app's shutdown hook after open connections close, so without the flag an in-flight stream delays shutdown until it ends (observed: 14.9 s). When the server stops (SIGTERM/Ctrl+C), the app cancels active and queued streams (recorded as `cancelled`) benchmark jobs and experiment runs (partial record stored as `cancelled`), waits up to `INFERX_SHUTDOWN_GRACE_S` (default 10 s) for work to drain, unloads the model if it is idle, and closes the database engine. A generation that ignores cancel (for example a long non-streaming `generate` inside a benchmark) can outlast the grace period: the model is then left loaded and the process exits when the server's own timeout ends. In-flight jobs are not resumed after a restart.

## Precision matrix (v3.2.1)

`POST /v1/benchmarks/matrix` benchmarks one prompt at several precisions, one after another, each in its own worker process, and compares each with a float32 reference run first. Each variant is an ordinary benchmark record (so the regression and cost routes work on it) whose `environment` carries `precision` and `resolved_dtype`. The response lists `variants` in run order: `precision`, `status` (`pending`, `running`, `completed`, `failed`, `cancelled`, `skipped`), `resolved_dtype`, `benchmark_id`, `error_code`, `agreement`, `deterministic` and, on the single-matrix `GET`, `medians`, `lengths_differ` and `speed`.

- `agreement` (not on the reference): `exact_match`, `common_prefix_tokens`, `output_tokens`, `reference_tokens`, `position_agreement` (equal positions divided by the longer length). It is computed from the first measured run's output token ids during the run; the ids are discarded and never stored or logged. It is agreement with float32 on one prompt, not accuracy. `deterministic` says whether every measured run of the variant produced the same ids.
- `medians`: `ttft_ms`, `tpot_ms`, `total_ms`, `decode_tps` of the variant's record (`null` where no run has a value). `lengths_differ`: true when the variant did not produce exactly as many tokens as float32.
- `speed`: for each of those metrics the v3.2.0 verdict of the variant against the float32 record (5% tolerance), computed on each read **once the matrix has stopped** (`null` while it runs, so reading it does not load the machine being measured). When `lengths_differ` is true there is no `total_ms` verdict: a variant that stops early is not faster.
- Matrix `status`: `completed` when the reference finished (a variant can still be `failed`), `failed` when the reference failed or a restart interrupted it, `cancelled`.
- Only benchmark mode `process` supports it; `inline` and `remote` return 422 `matrix_unavailable`. The API keeps the request gate and the model busy for the whole matrix, as for any job (live requests wait or get 429, and the model cannot be unloaded), and each variant loads its own model copy in turn. Variants are measured one after another in a fixed order, so a change in machine load or temperature between them shows up as a speed difference that the interval does not cover.
