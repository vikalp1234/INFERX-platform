# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
