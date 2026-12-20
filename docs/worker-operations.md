# Running a standalone benchmark worker

A standalone worker is a separate process that keeps the model loaded and takes benchmark jobs from the API. It is the v2.3.2 way to run benchmarks away from the API process. The default (`INFERX_BENCHMARK_EXECUTION=process`) needs none of this. For local or trusted networks only: **no user authentication, not production-ready** (v4.0.0).

## What you need

- The backend installed on the worker's machine (same repository, `uv sync --frozen --extra ml`) and the same pinned model and revision as the API (`INFERX_MODEL_ID`, `INFERX_MODEL_REVISION`). A worker with another model or revision is refused at registration (409 `model_mismatch`).
- A shared token of at least 32 characters. Make one and keep it out of the repository, a shell history you share and any log:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put it in `INFERX_WORKER_TOKEN` in each process's environment or in an ignored `.env` file. Rotate it by changing both sides and restarting them.

## Start the API in remote mode

```bash
INFERX_BENCHMARK_EXECUTION=remote INFERX_WORKER_TOKEN=<token> uv run uvicorn app.main:app --port 8000
```

Without a long enough token the API refuses to start. In this mode `POST /v1/benchmarks/jobs` needs a connected, idle worker and answers 503 `worker_unavailable` otherwise.

## Start a worker

```bash
INFERX_WORKER_API_URL=http://127.0.0.1:8000 INFERX_WORKER_TOKEN=<token> uv run python -m app.worker
```

| Setting | Default | Meaning |
|---|---|---|
| `INFERX_WORKER_API_URL` | `http://127.0.0.1:8000` | the API. Plain `http://` to a non-loopback host is refused unless `INFERX_WORKER_ALLOW_INSECURE=true`: the token and prompts would travel in clear text |
| `INFERX_WORKER_TOKEN` | none | the shared token |
| `INFERX_WORKER_NAME` | host name | shown in `GET /v1/workers` and recorded in each record's `environment` |
| `INFERX_WORKER_DRAIN_TIMEOUT_S` | 60 | how long a stopping worker lets a running attempt finish |

Heartbeat interval, heartbeat timeout, job time limit, attempts and cancel grace are the API's settings (`INFERX_WORKER_HEARTBEAT_S`, `..._HEARTBEAT_TIMEOUT_S`, `..._JOB_TIMEOUT_S`, `..._MAX_ATTEMPTS`, `INFERX_SHUTDOWN_GRACE_S`); the worker learns them when it registers. `INFERX_WORKER_CLAIM_WAIT_S` (default 10) sets how long a claim request waits for work.

The worker never opens the database and never listens on a port.

## Check health

```bash
curl -s localhost:8000/v1/workers
```

States: `idle` (ready), `busy` (running an attempt), `draining` (stopping), `lost` (no contact for the heartbeat timeout; it comes back to `idle` on its next contact and is forgotten after 5 minutes).

## Stop a worker

Send SIGTERM (or Ctrl+C). An idle worker deregisters at once. A busy worker stops taking work and lets its attempt finish for up to `INFERX_WORKER_DRAIN_TIMEOUT_S`; past that it hands the attempt back, and the job is retried on another worker (or fails `worker_unavailable` if none is connected).

## What happens when things fail

| Situation | What you see | What to do |
|---|---|---|
| No worker connected when a job starts | 503 `worker_unavailable` | start a worker, or use the default mode |
| Worker process dies mid-job | the job is retried once (attempt 2) when a worker is idle again; otherwise `failed` / `worker_timeout` | restart the worker |
| Worker stops answering but is alive | the API gives up after the heartbeat timeout; the worker abandons the attempt itself | check the network or the machine |
| API restarts | a running job reads `failed` / `interrupted`; workers re-register by themselves (backoff up to 15 s) | start a new job |
| Wrong token | the worker prints "the API did not accept the worker token" and exits with status 2; the API counts `worker_auth_failures_total` | fix the token on one side |
| Wrong model or revision | the worker prints a fixed message and exits with status 2 | align `INFERX_MODEL_ID` and `INFERX_MODEL_REVISION` |
| Job cancelled | the worker is told in its next heartbeat reply and returns the partial record; if it does not stop within the shutdown grace the API gives up on it and the worker is marked `lost` | none |

## Limits

One API process, one job at a time, in-memory worker list (an API restart empties it), no waiting queue. The token holder is trusted: INFERX checks a record's shape and identity, not that the numbers are true. The prompt travels in clear text over plain HTTP; use loopback or put TLS in front. Records from a worker have `execution: remote_worker` and the worker's name in `environment`; the model stays loaded between jobs, so the first measured run is not a cold start. Each connected worker keeps one claim request open on the API, which uses one request thread of the server's pool (at most 16 workers by default, so up to 16 threads); a registration at the worker cap evicts a `lost` worker first, never a live one. The worker never follows an HTTP redirect, so the token is sent only to the configured API address. A result body is read only after the token is accepted.
