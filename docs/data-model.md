# Data model (v1.0.0 Plans A and B)

SQLite by default, created and upgraded by Alembic (`backend/migrations`). Default file `backend/data/inferx.db` (git-ignored). Set `INFERX_DATABASE_URL` to change it; `INFERX_DB_AUTO_MIGRATE=true` (default) runs `upgrade head` at API startup. Multi-instance deployments must migrate separately.

**PostgreSQL (v2.3.1).** `INFERX_DATABASE_URL=postgresql+psycopg://USER@HOST:5432/DBNAME` (`postgresql://` and `postgres://` are rewritten to the psycopg 3 driver) runs the same migrations 0001 to 0007 and the same repositories. Install the driver with `uv sync --extra postgres`; without it startup fails with a fixed message naming the extra. Verified on PostgreSQL 16 with psycopg 3 only. All timestamps are stored and returned as UTC whatever the server's timezone (before v2.3.1 an aware connection would have shifted them; SQLite was never affected). JSON columns use the dialect's JSON type. Limits: one API process per database (start-up recovery marks every queued or running job and experiment run `interrupted`, so a second process would mark the first one's); there is no tool to copy an existing SQLite file into PostgreSQL (export what you need through the API); the pool is SQLAlchemy's default with a liveness check (`pool_pre_ping`), not tuned. The URL can hold a password: keep it in the environment or an ignored `.env`, never in a committed file.

```mermaid
erDiagram
  inference_runs {
    string request_id PK "same value as the X-Request-ID header"
    datetime created_at "UTC"
    string kind "generate | stream"
    string model_id
    string revision "pinned commit SHA"
    string status "completed | failed | cancelled"
    string finish_reason "stop | length | cancelled | null"
    string error_code "null unless failed"
    int prompt_tokens
    int output_tokens
    json config "sampling and limits actually used"
    json token_offsets_ns "per-token stamps, ns after request start"
    float ttft_ms "measured"
    float tpot_ms "measured, null for one token"
    float decode_tps "measured, null for one token"
    float total_ms "measured"
    json environment "software and device snapshot"
    string source "live"
  }
```

## Benchmarks (Plan B, migration 0002)

```mermaid
erDiagram
  benchmark_runs {
    string benchmark_id PK "server-generated uuid4 hex"
    datetime created_at "UTC"
    string label "optional, validated, JSON-only on export"
    string status "completed | failed | cancelled"
    string error_code "null unless failed"
    string model_id
    string revision
    int prompt_tokens
    json config "generation config used"
    int warmup_runs "requested"
    int measured_runs "requested"
    json observations "per measured run: metrics + token_offsets_ns"
    json environment
    json limitations "fixed list per protocol version"
    string source "live"
    string protocol_version "inferx-bench-2 (0004 era); inferx-bench-1 and null = legacy keep their value"
    string prompt_sha256 "hex SHA-256 of the prompt, null = legacy (0003)"
    int prompt_chars "length in characters, null = legacy (0003)"
    json resources "resource summary sampled during measured runs; null = not captured (0004)"
  }
```

Summaries and percentiles are computed from `observations` on read; they are not stored (migration 0003 added the three protocol fields and migration 0004 the nullable `resources` summary, so older rows stay valid; only the summary is stored, never a resource time series). Like `inference_runs`, the table holds no prompt text, generated text or token IDs.

## Experiments (v2.0.0 Plan C, migration 0005)

```mermaid
erDiagram
  experiments ||--o{ experiment_runs : "has runs"
  experiment_runs ||--o{ benchmark_runs : "produces points"
  experiments {
    string experiment_id PK "server-generated uuid4 hex"
    string name "validated"
    string question "1..500 chars, user text (escaped in reports)"
    string kind "repeat | context_sweep"
    datetime created_at "UTC"
    int warmup_runs
    int measured_runs
    json config "generation config (greedy for sweeps)"
    string prompt_sha256 "repeat only; the text is never stored"
    int prompt_chars "repeat only"
    json sweep_targets "sweep only, ascending"
    string sweep_filler "sweep only: the recipe, not a stored prompt"
    string sweep_filler_version "sweep-filler-1"
  }
  experiment_runs {
    string run_id PK
    string experiment_id "indexed"
    datetime created_at
    datetime finished_at "null while running"
    string status "running | completed | failed | cancelled"
    string error_code "e.g. interrupted, inference_failed"
    int points_planned
    int points_done "completed points"
  }
  benchmark_runs {
    string experiment_id "null for ordinary benchmarks, indexed"
    string experiment_run_id "indexed"
    int point_index
    string point_label "repeat | context=N tokens"
    int kv_cache_estimate_bytes "DERIVED from model config, never measured"
  }
```

Relations are logical (no foreign keys), so deleting an experiment is done in code: its run rows and its point records go together, ordinary benchmarks stay. The five new `benchmark_runs` columns are nullable, so earlier rows stay valid. Experiments hold no prompt text: a repeat experiment keeps a hash and a length, a sweep keeps its recipe.

## Evaluations (v2.2.0, migration 0006)

One table, `evaluation_runs`, one row per finished evaluation (jobs are in memory, so there is no "running" row). Columns: `evaluation_id` (PK), `created_at`, `label`, `status` (`completed` | `failed` | `cancelled`), `error_code`, `model_id`, `revision`, `evaluator_name`, `evaluator_version`, `dataset_name`, `dataset_source`, `dataset_licence`, `dataset_sha256`, `dataset_item_count`, and JSON columns `config`, `items`, `environment`, `limitations`, plus `protocol_version`. Each element of `items` holds `index`, `status`, `score`, `failure_code`, `prompt_tokens`, `output_tokens`, `ttft_ms`, `total_ms` and `output_sha256`; summaries are computed on read. No column can hold dataset, reference, prompt or generated text. Indexes: `created_at` and `dataset_sha256`.

## Benchmark jobs (v2.3.0, migration 0007)

One table, `benchmark_jobs`, one row per benchmark job, written when the job starts, runs and ends. Columns: `job_id` (PK), `created_at`, `finished_at`, `status` (`queued` | `running` | `completed` | `failed` | `cancelled`), `label`, `completed_runs`, `total_runs`, `attempts`, `benchmark_id` (the stored record, if any) and `error_code`. No column can hold prompt or generated text (a test pins the column list). At startup, rows left `queued` or `running` by an earlier process become `failed` with `error_code: "interrupted"`. A storage failure here is logged and never fails the job. Index: `created_at`.

## What is not stored

No prompt text, no generated text, no token IDs. Only counts, configuration, timings and the environment. Prompt retention would be an explicit opt-in (not implemented). To delete data: `DELETE /v1/runs/{request_id}` or remove the SQLite file (and its `-wal`/`-shm` companions).

## Environment snapshot

Keys: `inferx_version` (`unknown` when the backend is not installed as a package), `python`, `platform`, `device`, `torch`, `transformers` (`not installed` when absent), `cpu_count` and `ram_total_mb` (strings; added in v2.0.0). Versions come from package metadata; torch and transformers are not imported to read them.

## Reproducing a run

`model_id` + `revision` + `config` (including `seed` for sampled runs) + `environment` identify what produced the stored timings. Seeded output is reproducible only on the same hardware and software versions.

## Measurement provenance

Stored timings are adapter-observed (`measured`) with the v0.2.0 boundaries (see [inference mechanics](inference-mechanics.md)). `source` is always `live`; demo data is never written here.

## Benchmark baselines (v3.2.0)

One table, `benchmark_baselines` (migration 0008): `name` (PK, up to 64 characters), `benchmark_id` and `created_at`. A name pointing at a benchmark record; no column can hold prompt or generated text (a test pins the column list). There is no foreign key: a baseline whose record has been deleted is removed the next time baselines are read. At most 100 rows.

## Precision matrices (v3.2.1)

One table, `benchmark_matrices` (migration 0009): `matrix_id` (PK), `status`, `created_at`, `finished_at`, `error_code`, `prompt_sha256`, `prompt_chars`, `config` (JSON: max new tokens, run counts, label) and `variants` (JSON: per variant its precision, status, resolved dtype, benchmark record id, error code, agreement numbers and whether its runs were identical). No column can hold prompt text, generated text or output token ids (a test pins the column list and a privacy test scans every row). Each variant's benchmark record is stored as usual in `benchmark_runs`. At most 50 matrices are kept; a new one is refused (409) when the table is full, until one is deleted (`DELETE /v1/benchmarks/matrix/{id}`, which leaves the benchmark records). Benchmark `environment` gains `precision` and `resolved_dtype` from v3.2.1 (older records lack them).
