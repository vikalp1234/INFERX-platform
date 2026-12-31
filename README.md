# INFERX

**LLM Inference Engineering Platform — Understand. Measure. Optimize.**

INFERX is an open-source engineering platform to understand, inspect, measure, compare and optimize LLM inference and model serving. It is not just a chatbot.

> **Status: v3.3.0, optional API keys (tagged only after the owner approves; there are no v2.3.2 or v3.0.x tags).** A learning and measurement platform for local or trusted use: **no user accounts, no tenant isolation, not production-ready** (that is v4.0.0); [API keys](#api-keys) are optional and off by default. Do not expose it on a public network. Only the items marked IMPLEMENTED below exist; development stops here for now, and the rest of the roadmap is deferred (see [What is deferred](#what-is-deferred)).

## Roadmap status

| Capability | Target | Status |
|---|---|---|
| Transformers inference | v0.1 | IMPLEMENTED (see [evidence](docs/v0.1.0-verification.md)) |
| Sampling controls, per-request timings, KV estimate | v0.2 | IMPLEMENTED (see [evidence](docs/v0.2.0-verification.md)) |
| Model lifecycle controls and SQLite run history (v1.0.0 line, untagged) | v1.0 (plan A) | IMPLEMENTED (see [evidence](docs/v1.0.0-a-verification.md)) |
| Basic benchmarks API: warm-up + N runs, history, comparison, CSV/JSON export (v1.0.0 line, untagged; no UI yet) | v1.0 (plan B) | IMPLEMENTED (see [evidence](docs/v1.0.0-b-verification.md)) |
| Frontend foundation, dashboard and model registry (v1.0.0 line, untagged) | v1.0 (plan C) | IMPLEMENTED (see [evidence](docs/v1.0.0-c-verification.md)) |
| HTTP API and SSE streaming (no auth; local use) | v0.3 | IMPLEMENTED (see [evidence](docs/v0.3.0-verification.md)) |
| Streaming playground, inference visualizer, benchmark lab UI, demo data, end-to-end test (v1.0.0 line, untagged) | v1.0 (plan D) | IMPLEMENTED (see [evidence](docs/v1.0.0-verification.md)) |
| Core learning platform (all of the above) | v1.0 | RELEASED (v1.0.0) |
| Statistics and benchmark protocol: percentiles with minimum-sample rules, prompt hash, 200-run cap (v2.0.0 line, plan A, untagged) | v2.0 (plan A) | IMPLEMENTED (see [evidence](docs/v2.0.0-a-verification.md)) |
| Resource capture during benchmarks and a system snapshot: process/machine CPU and memory, GPU explicitly not captured (v2.0.0 line, plan B, untagged) | v2.0 (plan B) | IMPLEMENTED (see [evidence](docs/v2.0.0-b-verification.md)) |
| Experiments, context-length sweeps and reports through the API: deterministic synthetic prompts, background runs with cancel and recovery, results with early-stop flags and a derived KV estimate, Markdown and HTML reports (v2.0.0 line, plan C; the UI is plan D) | v2.0 (plan C) | IMPLEMENTED (see [evidence](docs/v2.0.0-c-verification.md) and [architecture](docs/architecture/v2.0.0-experiments.md)) |
| Engine capabilities: declared per engine, unsupported controls rejected with 422 `unsupported_capability`, engine recorded in results, `INFERX_ENGINE`, shared adapter contract suite, UI gating (v2.1.0 line; no second real engine yet, vLLM planned) | v2.1 | IMPLEMENTED (see [evidence](docs/v2.1.0-verification.md) and [architecture](docs/architecture/v2.1.0-engine-capabilities.md)) |
| Benchmark worker: benchmark jobs measure in a supervised child process with heartbeats, bounded retries and stored job status (no prompt text); a worker crash or hang ends the attempt, not the API; only benchmark jobs use it (separate worker deployment is `PLANNED`) | v2.3 | IMPLEMENTED (see [architecture](docs/architecture/v2.3.0-benchmark-worker.md); evidence in [docs/v2.3.1-verification.md](docs/v2.3.1-verification.md)) |
| Regression checks and cost estimates: named baselines, a bootstrap-interval verdict per metric (at least 5 values per side, tolerance, comparability checks), and a cost estimate from a price you enter, with stated assumptions; derived from stored observations, CPU runs are noisy (v3.2.0 line) | v3.2 | IMPLEMENTED (see [architecture](docs/architecture/v3.2.0-regression-and-cost.md)) |
| Precision variants and a CPU quantization matrix: load the model in float32, bfloat16, float16 or INT8 dynamic, record the precision, and benchmark several against float32 with a token-agreement check; CPU only, agreement on one prompt is not accuracy (v3.2.1 line) | v3.2 | IMPLEMENTED (see [architecture](docs/architecture/v3.2.1-precision-matrix.md)) |
| Standalone benchmark worker: `INFERX_BENCHMARK_EXECUTION=remote` runs benchmark jobs on a worker you start (`python -m app.worker`) that keeps its model loaded and pulls jobs over HTTP with a shared token; worker health routes; one API process, one job at a time (v2.3.2 line) | v2.3 | IMPLEMENTED (see [architecture](docs/architecture/v2.3.2-worker-deployment.md) and [operations](docs/worker-operations.md)) |
| PostgreSQL: the same code runs on PostgreSQL 16 through `INFERX_DATABASE_URL` (optional `postgres` extra); SQLite stays the default; one API process per database (v2.3.1 line; verified on PostgreSQL 16 only) | v2.3 | IMPLEMENTED (see [architecture](docs/architecture/v2.3.1-postgresql.md)) |
| Observability: in-process metrics (requests, status classes, queue depth, latency histograms with bucket-bound quantiles, failures by code), a bounded failure-event buffer, an access log line per request, two read-only routes and an Observability page; not persisted, no Prometheus or traces yet (v2.2.1 line) | v2.2 | IMPLEMENTED (see [architecture](docs/architecture/v2.2.1-observability.md); evidence in [docs/v2.2.1-verification.md](docs/v2.2.1-verification.md)) |
| Evaluation: bundled and pasted JSON Lines datasets, three deterministic lexical evaluators (`exact_match`, `contains`, `token_f1`), background jobs with cancel, scores and latency stored without any text, compare and JSON/Markdown export, Evaluation page (v2.2.0 line; protocol `inferx-eval-1`; observability is v2.2.1) | v2.2 | IMPLEMENTED (see [evidence](docs/v2.2.0-verification.md), [protocol](docs/evaluation-protocol.md) and [architecture](docs/architecture/v2.2.0-evaluation.md)) |
| Load/unload timeouts, graceful shutdown, cancellable benchmark jobs, queued-disconnect handling (v1.1.0 candidate, untagged) | v1.1 | IMPLEMENTED (see [evidence](docs/v1.1.0-verification.md)) |
| Experiments page, demo experiments and the v2.0.0 release gate (v2.0.0 line, plan D) | v2.0 (plan D) | IMPLEMENTED (see [evidence](docs/v2.0.0-d-verification.md), [release gate](docs/v2.0.0-verification.md) and [architecture](docs/architecture/v2.0.0-experiments-ui.md)) |
| Performance Lab: statistics, resources, experiments and their UI | v2.0 | RELEASED (v2.0.0) |
| Multi-engine adapters | v3.0 | PLANNED |
| API keys: optional, stored hashed, with expiry, revocation and a per-key rate limit; off by default; every key can do everything (v3.3.0 line) | v3.3 | IMPLEMENTED (see [evidence](docs/v3.3.0-verification.md)) |
| RBAC and tenant isolation | v3.3 / v4.0 | PLANNED |
| Production operations | v4.0 | PLANNED |

## Ownership

Vikalp Chaurasia is the named owner: responsible for monitoring, incidents, upgrades and support. This names a person; it does not by itself meet the other v4.0.0 release gates.

## What is deferred

Not built, and not promised by this release:

- Prefix caching and speculative decoding (v3.2.2), batching experiments, GPU quantization.
- A second inference engine, such as vLLM, which needs a GPU (v3.0.0).
- Plugins and community extensions (v3.1).
- Login, roles, tenant isolation and quotas (v3.3 / v4.0).
- The other v4.0.0 release gates: security review, load and soak tests, backup and restore drills, and deployment.

Status changes only when code, tests or recorded evidence exist.

## Quick start (development)

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
cd backend
uv sync                 # core dependencies only (no PyTorch)
uv run pytest           # unit and contract tests with a fake model
uv run uvicorn app.main:app   # GET /health -> {"status": "ok"}; API on 127.0.0.1:8000
```

To run a real model locally (downloads weights into your Hugging Face cache):

```bash
cp ../.env.example .env          # local, git-ignored
uv sync --extra ml
uv run python -m app.bootstrap.cli "The capital of France is"
uv run python -m app.bootstrap.cli "The capital of France is" --temperature 0.8 --seed 7 --metrics
uv run pytest -m model           # real-model contract tests
```

## HTTP API (local use)

```bash
INFERX_AUTOLOAD_MODEL=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8000   # needs uv sync --extra ml
curl -N -X POST http://127.0.0.1:8000/v1/generate/stream \
  -H 'Content-Type: application/json' \
  -d '{"prompt": "The capital of France is", "max_new_tokens": 16}'
```

Routes: `GET /health`, `GET /v1/model`, `POST /v1/model/load|unload` (off by default), `POST /v1/tokenize`, `POST /v1/generate`, `POST /v1/generate/stream`, `GET|DELETE /v1/runs`, `/v1/benchmarks` (including background `/v1/benchmarks/jobs`), `/v1/experiments` (saved experiments, results and reports), `/v1/experiment-runs` (background runs) and `GET /v1/system/resources`. See the [API reference](docs/api.md).

## API keys

Off by default. Added in v3.3.0. To require a key on every route except `/health`:

```bash
cd backend
uv run python -m app.bootstrap.keys_cli create --name laptop      # prints the key once
uv run python -m app.bootstrap.keys_cli list
uv run python -m app.bootstrap.keys_cli revoke <id>
INFERX_API_KEY_AUTH=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Send it as `Authorization: Bearer <key>`; the web app asks for it and keeps it only while the page is open. Run `keys_cli` against the same database as the server (it prints which one it used). Each key may make `INFERX_API_KEY_REQUESTS_PER_MINUTE` requests (default 600, `0` for no limit).

- **Put TLS in front** if the API is reachable beyond your own machine: over plain HTTP the key travels in clear text.
- **All keys see and change the same data**, and any valid key can do everything the API allows. There are no users or roles.
- With keys on, a database outage stops every request, and the interactive `/docs` page cannot be used.

## Frontend and the full app (v1.0.0 line)

Two terminals. The backend needs the `ml` extra for a real model; `INFERX_MODEL_CONTROL_ENABLED=true` lets the UI load and unload it (or use `INFERX_AUTOLOAD_MODEL=true` to load at startup).

```bash
cd backend && uv sync --extra ml
INFERX_MODEL_CONTROL_ENABLED=true uv run uvicorn app.main:app --timeout-graceful-shutdown 10
```

The inference engine is configuration (`INFERX_ENGINE`, default `transformers`, currently the only one; see [API reference](docs/api.md#engines-and-capabilities-v210)).

```bash
cd frontend && npm ci && npm run dev        # http://localhost:5173, proxies /v1 to the backend on :8000
VITE_DEMO_MODE=true npm run dev             # labelled demo data, no backend needed
npm run e2e                                  # end-to-end test against a fake-model backend (needs uv; see docs/frontend.md)
```

Pages: Overview, Playground (streaming), Visualizer, Benchmarks, Model registry. See the [user guide](docs/user-guide.md).

See [user guide](docs/user-guide.md) · [frontend docs](docs/frontend.md) · [architecture](docs/architecture/v1.0.0-frontend-foundation.md), [playground/visualizer architecture](docs/architecture/v1.0.0-playground-visualizer.md) · [v1.0.0 verification](docs/v1.0.0-verification.md) · [Plan C verification](docs/v1.0.0-c-verification.md).

## Documentation

- [Benchmark protocol `inferx-bench-1`](docs/benchmark-protocol.md)

- [Data model](docs/data-model.md) · [Lifecycle and persistence architecture](docs/architecture/v1.0.0-backend-lifecycle-persistence.md) · [Plan A verification](docs/v1.0.0-a-verification.md)
- [Basic benchmarks architecture](docs/architecture/v1.0.0-basic-benchmarks.md) · [Plan B verification](docs/v1.0.0-b-verification.md)
- [API reference](docs/api.md) · [v0.3.0 verification](docs/v0.3.0-verification.md) · [v0.3.0 component graph](docs/architecture/v0.3.0-components.md)
- [Inference mechanics](docs/inference-mechanics.md) · [v0.2.0 verification](docs/v0.2.0-verification.md) · [v0.2.0 component graph](docs/architecture/v0.2.0-components.md) · [Notebook](notebooks/01_inference_mechanics.ipynb)
- [Approved models](docs/models.md) · [v0.1.0 verification](docs/v0.1.0-verification.md) · [v0.1.0 component graph](docs/architecture/v0.1.0-components.md)

- [Master implementation guide](docs/MASTER_IMPLEMENTATION_GUIDE.md)
- [Engineering rules (CLAUDE.md)](CLAUDE.md)
- [Security policy](docs/security-policy.md) and [reporting](SECURITY.md)
- [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)

## License

Apache-2.0. Model weights and datasets carry their own, separate licenses.
