# Data model (v1.0.0 Plans A and B)

SQLite, single instance, created and upgraded by Alembic (`backend/migrations`). Default file `backend/data/inferx.db` (git-ignored). Set `INFERX_DATABASE_URL` to change it; `INFERX_DB_AUTO_MIGRATE=true` (default) runs `upgrade head` at API startup. Multi-instance deployments must migrate separately.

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

## What is not stored

No prompt text, no generated text, no token IDs. Only counts, configuration, timings and the environment. Prompt retention would be an explicit opt-in (not implemented). To delete data: `DELETE /v1/runs/{request_id}` or remove the SQLite file (and its `-wal`/`-shm` companions).

## Environment snapshot

Keys: `inferx_version` (`unknown` when the backend is not installed as a package), `python`, `platform`, `device`, `torch`, `transformers` (`not installed` when absent), `cpu_count` and `ram_total_mb` (strings; added in v2.0.0). Versions come from package metadata; torch and transformers are not imported to read them.

## Reproducing a run

`model_id` + `revision` + `config` (including `seed` for sampled runs) + `environment` identify what produced the stored timings. Seeded output is reproducible only on the same hardware and software versions.

## Measurement provenance

Stored timings are adapter-observed (`measured`) with the v0.2.0 boundaries (see [inference mechanics](inference-mechanics.md)). `source` is always `live`; demo data is never written here.
