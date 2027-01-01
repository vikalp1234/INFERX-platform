# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- End-to-end tests with API keys required.

### Fixed
- A Cancel click made before a running job's status had loaded was ignored (benchmarks, evaluations, experiments).

## [3.3.0] - 2026-12-31

Optional API keys with a per-key rate limit. Off by default; no users, roles or tenant isolation, **not production-ready** (v4.0.0). Evidence: [docs/v3.3.0-verification.md](docs/v3.3.0-verification.md).

### Added
- **API keys (v3.3.0 line), off by default.** `INFERX_API_KEY_AUTH=true` requires `Authorization: Bearer <key>` on every route except `/health` and the worker routes. Keys are created, listed and revoked with `python -m app.bootstrap.keys_cli`, stored as SHA-256 only, with optional expiry (table `api_keys`, migration 0010). Per-key request limit `INFERX_API_KEY_REQUESTS_PER_MINUTE` (default 600). New error codes `unauthorized` and `rate_limited`, counter `api_key_auth_failures_total`, access-log field `api_key_id`. The web app asks for a key and keeps it in memory only. No new dependency. Design: [v3.3.0 design](docs/superpowers/specs/2026-12-28-v3.3.0-api-keys-design.md).
- Limits: no users, roles or tenant isolation (all keys share all data); TLS is not provided; with keys on, a database outage stops every request and `/docs` cannot be used; the limit is per process. Not production-ready.

## [3.2.1] - 2026-12-28

Precision variants, the CPU precision matrix and a fix to the regression check. The closing release of this stage: v3.2.2 and later roadmap items are deferred. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Evidence: [docs/v3.2.1-verification.md](docs/v3.2.1-verification.md).

### Fixed
- **Total time across different output lengths.** The regression check could call a run that stopped early "faster". It now gives no `total_ms` verdict unless every run of both records produced the same number of tokens, and both it and `GET /v1/benchmarks/compare` warn when the counts differ. Affects v3.2.0.

### Added
- **Precision variants and the precision matrix (v3.2.1 line).** The Transformers engine can load the model as `float32`, `bfloat16`, `float16` or `int8_dynamic` (PyTorch dynamic INT8 on the `Linear` layers, CPU only; `checkpoint` stays the default and is today's behaviour). `INFERX_MODEL_PRECISION` sets the API's own model; every new benchmark record carries `precision` and `resolved_dtype` in its environment, and `GET /v1/model` lists `engine.precisions` (the `quantization` capability is now true). `POST /v1/benchmarks/matrix` benchmarks one prompt at several precisions one after another, each in its own worker process with float32 first as the reference, and returns per variant the record, the v3.2.0 speed verdict against float32 and token-agreement numbers (identical output, common prefix, position agreement) computed from output token ids that are discarded and never stored or logged. Routes: `GET /v1/benchmarks/matrix`, `GET /v1/benchmarks/matrix/{id}`, `POST /v1/benchmarks/matrix/{id}/cancel`, `DELETE /v1/benchmarks/matrix/{id}`; speed verdicts once a matrix stops, and no total-time verdict between outputs of different lengths; table `benchmark_matrices` (migration 0009, numbers and codes only); error codes `matrix_not_found` and `matrix_unavailable` (needs benchmark mode `process`); a precision matrix panel on the Benchmark page. No new dependency. Design: [v3.2.1 design](docs/superpowers/specs/2026-12-22-v3.2.1-precision-matrix-design.md).
- Limits: agreement with float32 on one prompt is not accuracy; greedy decoding only; CPU only (no GPU quantization, INT4 or pre-quantized checkpoints); INT8 uses an API PyTorch has deprecated in favour of `torchao`; a matrix takes minutes and holds the model busy; at most 4 precisions besides float32 and 50 stored matrices; `inline` and `remote` modes cannot run a matrix; variants are measured one after another, so load or temperature drift between them can read as a speed difference; **records made before v3.2.1 carry no precision (they were measured in the checkpoint dtype, bfloat16 for SmolLM2-360M)**; one prompt, one machine, ten runs per variant in the recorded example.

## [3.2.0] - 2026-12-21

Standalone benchmark worker (the v2.3.2 work, never tagged on its own) and regression checks with cost estimates. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Evidence: [docs/v3.2.0-verification.md](docs/v3.2.0-verification.md).

### Added
- **Regression checks and cost estimates (v3.2.0 line).** Save a benchmark record as a named baseline (`PUT /v1/benchmarks/baselines/{name}`, migration 0008) and check a later record against it (`GET /v1/benchmarks/regression`): per metric, the medians, their difference and a 95% bootstrap interval (2000 resamples, fixed seed), with a verdict `regression`, `improvement`, `no_detectable_change` or `insufficient_data` (fewer than 5 values per side); a configurable tolerance (default 5%); records that measured different things are `not_comparable` with reasons. `GET /v1/benchmarks/cost` gives cost per million output tokens and per request from a price and currency label you supply, always with its assumptions and marked as an estimate. Two panels on the Benchmark page (unavailable in demo mode). No new dependency, no engine or worker change. New error codes `baseline_not_found` and `benchmark_not_completed`. Limits: noisy CPU runs give wide intervals so many real changes read "no detectable change"; the median ignores the shape of the distribution; the verdict does not say why a difference exists; cost is only as good as the price you enter and excludes idle time, load time and batching; no GPU measurements. Design: [v3.2.0 design](docs/superpowers/specs/2026-12-22-v3.2.0-regression-and-cost-design.md).
- **Standalone benchmark worker (v2.3.2).** `INFERX_BENCHMARK_EXECUTION=remote` runs benchmark jobs on a worker you start yourself (`python -m app.worker`). The worker keeps its model loaded, registers with the API, and pulls jobs over HTTP with a shared bearer token (`INFERX_WORKER_TOKEN`, at least 32 characters); the prompt stays in the API's memory until a worker claims it and is never stored or logged. Heartbeats, bounded retries, cancel and a job time limit work as in v2.3.0; a lost lease retries the job and a late result for it is rejected (409 `stale_attempt`), so a job still yields at most one record. The API checks a worker's model and revision at registration (409 `model_mismatch`) and validates each result against its task. A worker drains on SIGTERM. New routes: public `GET /v1/workers` and `GET /v1/workers/{id}` (health: state, last contact, counters), and internal token-protected routes under `/v1/internal/workers` (only in `remote` mode, hidden from OpenAPI). New settings `INFERX_WORKER_TOKEN`, `INFERX_WORKER_API_URL`, `INFERX_WORKER_NAME`, `INFERX_WORKER_DRAIN_TIMEOUT_S`, `INFERX_WORKER_ALLOW_INSECURE`, `INFERX_WORKER_CLAIM_WAIT_S`; new counter `worker_auth_failures_total`; new error codes `worker_unavailable`, `worker_not_found`, `unauthorized_worker`, `model_mismatch`, `stale_attempt`, `invalid_worker_message`. The benchmarks page explains how to connect a worker. No new dependency. Guide: [docs/worker-operations.md](docs/worker-operations.md).
- Limits: one API process (the worker list is in memory and an API restart empties it; workers re-register by themselves and a running job reads `failed` / `interrupted`); one job at a time; the token holder is trusted (a fabricated result would be accepted if it is well-formed and matches its task); the prompt crosses the network in clear text unless TLS is put in front; no Workers page in the UI; a claim request holds one API request thread per connected worker; the default `process` and the `inline` modes are unchanged.

## [2.3.1] - 2026-12-20

Benchmark jobs in a supervised worker process, PostgreSQL support, and the dark theme (v2.3.0 was never tagged; its work ships here). For local or trusted use; **no authentication, not production-ready** (v4.0.0). Evidence: [docs/v2.3.1-verification.md](docs/v2.3.1-verification.md); architecture: [benchmark worker](docs/architecture/v2.3.0-benchmark-worker.md), [PostgreSQL](docs/architecture/v2.3.1-postgresql.md).

### Added
- **Benchmark worker process.** Benchmark jobs (`POST /v1/benchmarks/jobs`) now measure in a supervised child process: a crash, hang or out-of-memory kill there ends the attempt, not the API. The worker sends heartbeats; a silent or vanished worker is retried once from zero (`INFERX_WORKER_MAX_ATTEMPTS`, default 2); a job over `INFERX_WORKER_JOB_TIMEOUT_S` fails without a retry; errors reported by the model are not retried. New job failure codes `worker_crashed` and `worker_timeout`; the job response gains `attempts`. Job status is stored in a new `benchmark_jobs` table (migration 0007, no prompt text), and a job a restart cut short reads `failed` / `interrupted`. The prompt travels only over an in-memory pipe. Records from a worker have `execution: worker_process` in their environment. New counter `worker_attempts_total`. The benchmarks page shows the attempt number and explains the new failure codes. `INFERX_BENCHMARK_EXECUTION=inline` keeps the old in-API behaviour.
- Limits: only benchmark jobs use the worker (the synchronous benchmark, experiment runs and evaluations still run in the API process); the worker loads its own copy of the model, so model memory is roughly doubled while a job runs; there is no separately deployed worker and no PostgreSQL yet (later v2.3.x).
- **PostgreSQL support (v2.3.1).** `INFERX_DATABASE_URL=postgresql+psycopg://…` runs the same migrations (0001 to 0007) and repositories on PostgreSQL 16; `postgresql://` and `postgres://` are rewritten to the psycopg 3 driver. The driver is the optional `postgres` extra (`uv sync --extra postgres`); without it startup fails with a fixed message. An unsupported scheme or an unreachable database stops with a message that never contains the URL, host or password. `pool_pre_ping` recovers from a dropped connection. SQLite remains the default and is unchanged. A new CI job `postgres` runs the database tests against a PostgreSQL 16 service container, and the repository, migration and privacy tests can run on either database (`INFERX_TEST_DATABASE_URL`).
- Limits: verified on PostgreSQL 16 and psycopg 3 only; one API process per database; no tool to copy SQLite data across; no pool tuning.

### Changed
- **Frontend theme.** A dark navy theme with violet, blue and pink accents: glass-style cards, gradient navigation and buttons, a gradient page title, and glowing model-state badges. Motion: a slow background glow, a soft rise on every page change, hover lift and glow on cards and buttons, a pulsing ready badge and a shimmer while the model loads or unloads. All motion stops under `prefers-reduced-motion`. The theme is dark only (the light theme is removed). No behaviour, API or data change; no new dependency.
- The page `<main>` no longer draws a focus ring around the whole page after navigation (it is only a programmatic focus target).

### Fixed
- **Timestamps on an aware connection.** `UTCDateTime` relabelled an aware value as UTC instead of converting it, which would have shifted every stored time by the server's timezone offset on PostgreSQL (found by a spike; SQLite was never affected).

## [2.2.1] - 2026-12-16

Observability: in-process metrics, a bounded failure-event buffer, an access log line per request, two read-only routes and an Observability page. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Metrics are per server process and reset on restart. Evidence: [docs/v2.2.1-verification.md](docs/v2.2.1-verification.md); architecture: [docs/architecture/v2.2.1-observability.md](docs/architecture/v2.2.1-observability.md).

### Added
- **Metrics port and registry.** An application-owned `MetricsPort` (no-op default) is injected into the request gate, model lifecycle, run recorder, benchmark and evaluation use cases and the job services; `InMemoryMetrics` (infrastructure) implements it with a fixed catalogue, fixed-bucket histograms and a lock-protected registry. Closed label values outside their set, and more than 64 distinct `route` or `error_code` values, are stored as `other`. A registry failure is counted in `internal_errors` and never raised into a request.
- **What is measured:** requests by route template, method and status class (`2xx|3xx|4xx|5xx|aborted`), request duration, queue depth (`queue_waiting`, `queue_running`), wait time and rejections (`full`, `wait_timeout`, `cancelled_while_queued`), model load and unload time and failures, inferences by kind and outcome with TTFT, total time and output tokens, and job outcomes. A stream is timed to its end; a client disconnect is `aborted`, not an error; an error event inside a stream is one failure event with its code.
- **Failure events:** a ring buffer (`INFERX_EVENT_BUFFER_SIZE`, default 200, valid 10 to 2000) of failed requests (time, request ID, route template, method, status, error code, duration) with a `dropped` count.
- **Access log:** one `http_request` line per request (`route` template or `unmatched`, `method`, `status`, `duration_ms`, `request_id`; WARNING for 5xx). The server now configures JSON logging on stderr at startup (it was configured only by the CLI before).
- **Routes:** `GET /v1/observability/summary` and `GET /v1/observability/events?limit=` (1 to 200, default 50; `422 invalid_request` otherwise). Quantiles are the upper bound of the histogram bucket holding them, reported only at 5, 20 and 100 samples for p50, p95 and p99, else `null` with `insufficient_samples`; above the largest bucket is `null` with `above_range`.
- **Observability page** (`/observability`): queue and model state, request counts and error rate, status table, errors by code, latency tables with "n/a (insufficient samples: n of m needed)" instead of a number, model load and unload, recent failures (text only), system resources, Refresh and an opt-in 5 s auto-refresh that pauses while the tab is hidden. Demo mode shows labelled fixtures and cannot auto-refresh.
- No new dependency, no migration. Privacy: no prompt, dataset, reference or generated text, raw URL path, query string or header value enters a metric, label, event or INFERX log line (tested with marker strings across generate, stream, benchmark, evaluation, labels, headers, paths and query strings).

### Not included
No Prometheus `/metrics` endpoint, no OpenTelemetry traces, no persistence of metrics, no alerting, no multi-process aggregation (all `PLANNED`). Uvicorn's own access log still prints raw URL paths (see the security policy, section 16).

## [2.2.0] - 2026-12-15

Evaluation: score the loaded model on a dataset with a deterministic evaluator, beside its latency. Protocol `inferx-eval-1`. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Observability (metrics and traces) is the later v2.2.1. Evidence: [docs/v2.2.0-verification.md](docs/v2.2.0-verification.md); protocol: [docs/evaluation-protocol.md](docs/evaluation-protocol.md); architecture: [docs/architecture/v2.2.0-evaluation.md](docs/architecture/v2.2.0-evaluation.md).

### Added
- **Datasets** as JSON Lines (`prompt`, `reference`) pasted or chosen from the bundled `sample-arithmetic-v1` (20 synthetic completion-style items). Caps `INFERX_EVAL_MAX_ITEMS` (100) and `INFERX_EVAL_MAX_DATASET_BYTES` (1,048,576), checked before any model work; a malformed dataset is `422 invalid_dataset` with a line number and fixed text, never content. A pasted dataset needs name, source and licence (supplier-stated, not verified); the record stores them with the dataset's SHA-256.
- **Evaluators** `exact_match`, `contains`, `token_f1` (all version `1`; lexical, NFKC + casefold + whitespace normalisation; an empty reference never scores) with their limitations returned by `GET /v1/evaluators`.
- **Background evaluation jobs** (`/v1/evaluations/jobs`, poll, cancel) sharing the single exclusive slot with benchmark jobs and experiment runs (429 `overloaded` when busy); the capability guard runs first (`token_timings` and every used control). One failing item is recorded with its code and the run continues; cancel keeps a partial, incomplete record.
- **Records** (`/v1/evaluations`, `/v1/evaluations/{id}`) holding scores, counts, timings, failure codes and SHA-256 hashes of outputs. **Dataset, prompt, reference and generated text are never stored, logged, exported or returned.** Means are over scored items beside the failure count; all-failed gives `null` ("—"), never 0.
- **Compare** (`/v1/evaluations/compare`) refuses with 422 `evaluations_not_comparable` unless both are complete and share dataset hash, evaluator and evaluator version; otherwise means and deltas with fixed-text warnings. **Export** as JSON or Markdown, with no text.
- New error codes `invalid_dataset`, `evaluations_not_comparable`, `evaluation_not_found`, `evaluation_job_not_found`. The dataset route has its own body cap (`2 x INFERX_EVAL_MAX_DATASET_BYTES + 65536`); every other route keeps `INFERX_MAX_BODY_BYTES`.
- Migration 0006 (`evaluation_runs`). No new dependency.
- **Evaluation page** (`/evaluation`): sample or pasted dataset, evaluator with its limitations, capability-gated sampling controls, live progress and Cancel (a reloaded page re-adopts a running job), results with provenance, per-item table, percentiles or "insufficient samples", history, compare and JSON/Markdown download. Pasted text is cleared once the server accepts the job and never enters query caches, storage or URLs. Demo mode shows labelled fixtures and cannot run.

### Not included
No LLM-as-judge, semantic or code-execution evaluators, no dataset storage or library, no multi-turn or chat-template handling (prompts are sent as raw text, so instruct models do best on completion-style prompts), no observability (v2.2.1), no second engine.

## [2.1.0] - 2026-12-15

Engine capabilities: engines declare what they support and unsupported requests fail safely. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Evidence: [docs/v2.1.0-verification.md](docs/v2.1.0-verification.md); architecture: [docs/architecture/v2.1.0-engine-capabilities.md](docs/architecture/v2.1.0-engine-capabilities.md).

### Added
- `ModelExecutionPort.capabilities()` returning `EngineCapabilities`: ten flags (`streaming`, `cancellation`, `seed`, `top_k`, `top_p`, `repetition_penalty`, `token_timings`, `kv_cache_estimate`, `batching`, `quantization`) plus the engine name and version. The `transformers` engine declares everything except `batching` and `quantization`.
- **422 `unsupported_capability`** when a request uses a control the engine lacks (`seed: 0` counts as used; `repetition_penalty: 1.0` does not). The check runs first in generate, stream, benchmarks, benchmark jobs, experiment runs and the KV estimate: before the request queue and before anything is stored. The message names only the controls.
- `GET /v1/model` gains `engine` (`name`, `version`, `capabilities`). New runs, benchmarks and reports record `engine` and `engine_version` in the environment; benchmark compare warns "engine differs between the two benchmarks".
- `INFERX_ENGINE` (default `transformers`, the only registered engine); an unknown value stops startup with the registered names.
- Frontend: unsupported controls are disabled with "Not supported by the <engine> engine."; Run, Generate and Stop are disabled when their capability is missing; the Model registry page shows an Engine section; a server that reports no engine leaves everything enabled and claims nothing; demo mode shows a labelled demo engine.
- The shared adapter contract suite now checks declared capabilities and runs against the Transformers adapter (real model), the fake and a reduced test double. No new dependency, no migration.

### Not included
No vLLM adapter (no GPU available to build or verify it), no batching or concurrency experiments, no worker isolation; these remain planned.

## [2.0.0] - 2026-12-15

Performance Lab: honest statistics, resource capture, saved experiments and their UI. For local or trusted use; **no authentication, not production-ready** (v4.0.0). Release gate: [docs/v2.0.0-verification.md](docs/v2.0.0-verification.md).

### Added (v2.0.0 line, Plan A: statistics and the benchmark protocol)
- Benchmark protocol `inferx-bench-1` ([docs/benchmark-protocol.md](docs/benchmark-protocol.md)); records carry `protocol_version`, the prompt's SHA-256 and character count (never the text). Older records are shown as legacy.
- Percentiles p50/p95/p99 (linear interpolation, type 7) with sample count and method, shown only when n reaches 5 / 20 / 100, otherwise `null` with `insufficient_samples`; outlier counts (reported, never removed). Computed from the stored raw observations on read.
- Compare warns when protocol versions or prompt hashes differ. Benchmark Lab shows the protocol, prompt identity, percentiles or "insufficient samples" and outliers; demo data includes a 120-run record.
- Migration 0003 (three nullable columns).

### Added (v2.0.0 line, Plan B: resource capture)
- Benchmark protocol `inferx-bench-2`: while the measured runs execute (warm-ups excluded), a background thread samples server-process CPU and memory and machine CPU and RAM (`INFERX_RESOURCE_SAMPLE_INTERVAL_MS`, default 200, `0` = off, otherwise 50-5000). Only a summary is stored as `resources` on the benchmark record (also in the JSON export); GPU is always "not captured". Process CPU is percent of one core and can exceed 100.
- `GET /v1/system/resources`: a point-in-time snapshot (two reads 0.1 s apart); 503 `resources_unavailable` if the machine cannot be read.
- Environment snapshots gain `cpu_count` and `ram_total_mb`.
- Benchmark Lab shows "Resources during the measured runs" (records from earlier protocol versions say "Not captured by this protocol version"); the Overview page has a System resources card with a Refresh button (no polling).
- Migration 0004 (nullable `resources` JSON column; older rows stay valid).
- New dependency: `psutil` (BSD-3-Clause). Evidence: [docs/v2.0.0-b-verification.md](docs/v2.0.0-b-verification.md).

### Added (v2.0.0 line, Plan C: experiments, context sweeps and reports; API only)
- Saved **experiments** (`/v1/experiments`): `repeat` (one prompt measured repeatedly; only its SHA-256 and length are stored) or `context_sweep` (the same measurement at 1..7 prompt lengths from 16, 32, 64, 128, 256, 512 and 768 tokens, using deterministic synthetic prompts rebuilt from a stored recipe).
- Background **experiment runs** (`/v1/experiments/{id}/runs`, `/v1/experiment-runs/{run_id}`, cancel): points run sequentially as ordinary `inferx-bench-2` records tagged with the experiment, run, point index and label; cancel keeps the partial point, a failed point stops the run, a restart marks orphaned runs `failed` / `interrupted`. One run at a time across experiment runs and benchmark jobs.
- **Results** (`/v1/experiments/{id}/results`) with early-stop counts, a derived (never measured) KV-cache estimate per sweep point and fixed-text comparability warnings, and methodology-first **reports** (`/v1/experiments/{id}/report?format=md|html`; the HTML is self-contained with every dynamic string escaped and no scripts).
- Benchmark responses gain additive `experiment_id`, `experiment_run_id`, `point_index`, `point_label`, `kv_cache_estimate_bytes` (all `null` for ordinary benchmarks). New error codes `experiment_not_found`, `experiment_run_not_found`, `prompt_hash_mismatch`, `experiment_running`.
- Migration 0005 (two tables, five nullable columns on `benchmark_runs`). No new dependency. Evidence: [docs/v2.0.0-c-verification.md](docs/v2.0.0-c-verification.md). The experiments UI is Plan D.

### Added (v2.0.0 line, Plan D: experiments UI)
- **Experiments page** (`/experiments`): create from two templates (repeat a prompt, context-length sweep), run with progress and Cancel (a reloaded page re-adopts the running run), results with comparability warnings first, per-point statistics (p50/p95/p99 or "insufficient samples"), a raw-points chart with percentile markers, a latency-versus-context chart (each with a text table), resources per point, Markdown and HTML report download, and delete with confirmation. The prompt of a repeat experiment is never kept by the UI.
- Demo mode shows two invented experiments, every number badged `demo`; creating, running, cancelling, deleting and downloading are disabled.
- `GET /v1/experiment-runs?status=running` (additive) so a page can re-adopt the run in progress.
- No new dependency. Evidence: [docs/v2.0.0-d-verification.md](docs/v2.0.0-d-verification.md); architecture: [docs/architecture/v2.0.0-experiments-ui.md](docs/architecture/v2.0.0-experiments-ui.md).

### Fixed
- Benchmark Lab: after the tracked job vanished (for example a server restart mid-job) the Run button looked enabled but a click did nothing until the page was reloaded.

### Changed
- New benchmarks record `protocol_version` `inferx-bench-2` (was `inferx-bench-1`); the limitations list gains a sampling line. Comparing across versions shows the existing "protocol version differs" warning.
- `measured_runs` may be up to 200 (was 20).

## [1.1.0] - 2026-12-02

Reliability and cancellation. Backward compatible: every v1.0.0 route, status code and field is unchanged. Still no authentication; not production-ready. Evidence and the "not verified" list: [docs/v1.1.0-verification.md](docs/v1.1.0-verification.md).

### Added
- Background benchmark jobs: `POST /v1/benchmarks/jobs` (202), `GET /v1/benchmarks/jobs`, `GET /v1/benchmarks/jobs/{id}`, `POST /v1/benchmarks/jobs/{id}/cancel`; progress, one job at a time, cancel-by-ID, a `cancelled` benchmark status that keeps the partial results. The synchronous `POST /v1/benchmarks` is unchanged.
- Model load/unload timeouts (`INFERX_MODEL_LOAD_TIMEOUT_S`, `INFERX_MODEL_UNLOAD_TIMEOUT_S`); 504 `model_load_timeout` / `model_unload_timeout`; a late-finishing abandoned load is unloaded again and can never change the state.
- Graceful shutdown (`INFERX_SHUTDOWN_GRACE_S`): cancels active streams and jobs, waits for work to drain, unloads the model, disposes the database engine. Run uvicorn with `--timeout-graceful-shutdown N` so open streams cannot delay it indefinitely.
- Benchmark Lab runs benchmarks as jobs: live progress, a Cancel button, re-adoption of a running job after a reload.
- Error code `benchmark_job_not_found` (404); compare warns about cancelled records.

### Changed
- A streaming client that disconnects while queued now leaves the queue within about 0.1 s instead of waiting out `INFERX_QUEUE_WAIT_TIMEOUT_S`.
- The benchmark copy no longer says a running benchmark cannot be cancelled.

### Fixed
- The elapsed counter of a re-adopted job counts from the job's own start.
- A cancelled queue wait no longer leaves an unretrieved exception in the logs.

### Notes
- Cancel takes effect after the current generation finishes. Jobs are in memory (a restart loses an in-flight job). The load/unload timeouts are lower bounds when a native load holds the interpreter lock.

### Fixed
- `inferx_version` in environment snapshots now reports the real version in a source checkout instead of "unknown".

### Security
- FastAPI interactive docs (`/docs`, `/redoc`, `/openapi.json`) are not served when `INFERX_ENV=production`.

## [1.0.0] - 2026-12-01

A learning and measurement platform for local or trusted use. It has no authentication and is **not production-ready** (that is v4.0.0). Evidence and the "not verified" list: [docs/v1.0.0-verification.md](docs/v1.0.0-verification.md).

### Added (Plan D: playground, visualizer, benchmark lab)
- Playground: streaming generation over SSE with Stop, validation mirroring the server, a debounced prompt-token estimate, TTFT/TPOT/decode TPS/total (`measured`) and the KV-cache estimate (`derived`); prompts and output stay in memory only.
- Visualizer: real token pieces with visible whitespace, a per-token run timeline from the stored offsets (with a table alternative), the KV estimate for the last run and an "Illustrative, not measured" prefill/decode diagram.
- Benchmark Lab: run (warm-up + N), history, raw-observation chart (no percentiles), comparison with warnings first, CSV/JSON export, delete with confirmation; the UI states that a running benchmark cannot be cancelled.
- Chunk-safe SSE parser and `streamGenerate` (pre-stream errors as `ApiError`, `stream_ended_unexpectedly`, `network_error`, abort cancels the reader); demo adapter with a synthetic stream, benchmarks and run detail (demo mode cannot run or delete benchmarks).
- Five-page navigation with route-level code splitting (largest chunk 393 kB; Plan C's 799 kB chunk and its build warning are gone), focus moves to the page content on navigation, axe sweep over every page in loaded, error and demo states.
- End-to-end test (`npm run e2e`, CI job `e2e`): the real HTTP client against a real uvicorn process with the fake model.
- Docs: user guide, playground/visualizer architecture graphs, release-gate verification.

### Changed
- Backend (additive): `POST /v1/tokenize` also returns `tokens: [{id, text}]`; `token_ids` and `token_count` are unchanged.

### Fixed
- No horizontal page scroll at 375 px: the nav wraps, single-column grids can shrink, scroll containers are positioned (the Overview page had this problem since Plan C).

### Added (v1.0.0 line, Plan A: lifecycle and persistence)
- Model lifecycle state machine (`unloaded`, `loading`, `ready`, `busy`, `unloading`, `error`) with `state` on `GET /v1/model`; unload and load are refused while inference runs.
- `POST /v1/model/load` and `POST /v1/model/unload`, disabled by default (`INFERX_MODEL_CONTROL_ENABLED`).
- SQLite persistence (SQLAlchemy + Alembic) of every generate/stream run: config, token counts, raw per-token offsets, measured metrics and an environment snapshot; no prompt or response text.
- `GET /v1/runs`, `GET /v1/runs/{id}`, `DELETE /v1/runs/{id}`; new error codes `model_busy`, `model_loading`, `control_disabled`, `model_load_failed`, `run_not_found`, `persistence_unavailable`.
- New dependencies: `sqlalchemy`, `alembic`. New settings: `INFERX_DATABASE_URL`, `INFERX_DB_AUTO_MIGRATE`, `INFERX_DEVICE`.

### Added (v1.0.0 line, Plan B: basic benchmarks)
- `POST /v1/benchmarks` (warm-up + N measured runs, synchronous, raw per-token offsets kept), `GET /v1/benchmarks`, `GET /v1/benchmarks/{id}`, `DELETE`, `GET /v1/benchmarks/compare?a=&b=` (means, deltas and comparability warnings, no significance claims) and `GET /v1/benchmarks/{id}/export?format=csv|json`.
- SQLite table `benchmark_runs` (Alembic migration 0002); new error code `benchmark_not_found`.
- Summaries are n/min/mean/median/max only; every record carries a fixed limitations list ("not a benchmark protocol", "no percentiles").

### Added (v1.0.0 line, Plan C: frontend foundation)
- `frontend/`: React + TypeScript (strict) app with Vite, Tailwind, Recharts, React Router and TanStack Query; layered per Clean Architecture with ESLint-enforced boundaries; Vitest, Testing Library, MSW and axe tests; a `frontend` CI job.
- Overview dashboard (model status, recent runs, TTFT/decode TPS chart with text alternative, metric definitions) and Model registry page with guarded load/unload controls.
- Labelled demo mode (`VITE_DEMO_MODE=true`): synthetic data, persistent banner, `demo` badge on every number; live mode never falls back to demo data.
- Backend: `control_enabled` on `GET /v1/model` and the load/unload responses (additive).

### Security
- Prompt text and generated output are never written to browser storage, URLs or the query cache beyond the live view; the backend never stores them either.
- Frontend: no secrets in the bundle, text-only rendering (`dangerouslySetInnerHTML` banned), same-origin API access (no backend CORS).
- Model control is off by default; run history never stores prompts or generated text.

## [0.3.0] - 2026-11-28

### Added
- HTTP API: `GET /v1/model`, `POST /v1/tokenize`, `POST /v1/generate`, `POST /v1/generate/stream` (Server-Sent Events with `token` events and exactly one terminal `done` or `error`).
- Request IDs (`X-Request-ID`, validated), a stable error envelope, strict typed schemas, request body size limit.
- `RequestGate`: bounded concurrency and bounded waiting with overload responses (429 + `Retry-After`).
- `ModelExecutionPort.stream_generate` with cancellation; `finish_reason` on results; multi-byte-safe incremental decoding.
- Optional model autoload at startup (`INFERX_AUTOLOAD_MODEL`), new limits settings.
- Docs: API reference, v0.3.0 component graph, verification evidence, HTTP trust-boundary section in the security policy.

### Security
- The API has no authentication in this release: local or trusted-network use only (default bind loopback). Requests cannot choose models; unknown fields are rejected; prompts and generated text are never logged or echoed in errors.

### Notes
- A client that disconnects while still waiting for a slot is noticed only when the wait ends (at most `INFERX_QUEUE_WAIT_TIMEOUT_S`).

## [0.2.0] - 2026-11-28

### Added
- Sampling controls in `GenerationConfig`: `temperature` (0 = greedy), `top_k`, `top_p`, `repetition_penalty`, `seed`; invalid or contradictory combinations are rejected.
- `GenerationTimings` (TTFT, TPOT, decode TPS, total, raw per-token stamps) captured by the Transformers adapter with documented measurement boundaries.
- Derived KV-cache size estimate (`ModelArchitecture`, `estimate_kv_cache`, `EstimateKvCache`), labelled `derived_from_model_config`.
- CLI flags `--temperature --top-k --top-p --repetition-penalty --seed --metrics`; metrics JSON on stderr with a provenance label per value.
- Docs: inference mechanics, v0.2.0 component graph, verification evidence; an output-free notebook.

### Changed
- `ModelExecutionPort` gained `architecture()`; `generate()` results carry `timings`. Log allowlist gained numeric timing fields (still no prompt or response text).

### Notes
- Stop sequences, HTTP endpoints and percentile reporting are out of scope (v1.2.x, v0.3.0, v2.0.0).

## [0.1.0] - 2026-11-26

### Added
- Clean Architecture backend skeleton: domain (`ModelSpec`, `GenerationConfig`, results, errors), application (`ModelExecutionPort`, `LoadModel`, `TokenizePrompt`, `GenerateText`), settings, JSON logging, composition root.
- `TransformersInferenceAdapter` with a shared contract test suite (fake plus real model, real-model tests marked `model`).
- `GET /health` liveness endpoint and a CLI to load, tokenize and generate (exit codes 0/1/2).
- Import-boundary enforcement (import-linter) in CI.
- Docs: approved model notes, v0.1.0 component graph, verification evidence.

### Security
- Model revisions must be pinned 40-character SHAs; `trust_remote_code` is always off; prompts and generated text are never logged.

## Phase 0 — repository bootstrap (no release tag)

### Added
- Phase 0 repository bootstrap: ignore rules, governance and security docs, community files, uv backend skeleton, secret scanning and CI.
- Repository ruleset on `main`: pull request required, `secret-scan` and `backend` checks required, force pushes and deletions blocked.

### Fixed
- `.gitignore` now anchors the model-weights rules (`/models/`, `/backend/models/`) so a future `app/domain/models/` package is not ignored.
