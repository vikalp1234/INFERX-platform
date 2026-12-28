# Security Policy: Secrets, Credentials & Confidential Data

### 1. Core policy
INFERX must never store or publish secrets or confidential information in its Git repository. This applies to all branches, tags, commits, pull requests, releases, documentation, examples, tests, notebooks, build artifacts, and CI logs. A private repository is not a secrets vault.

### 2. Prohibited repository content
Never commit:
- API keys, bearer tokens, OAuth secrets, passwords, database credentials, connection strings containing credentials, cloud access keys, service-account JSON, signing keys, private keys, or private certificate material.
- Production or staging credentials, session cookies, recovery codes, webhook secrets, encryption keys, or secret-manager exports.
- Customer/user personal data, confidential business data, real production prompts or responses, database dumps, logs containing identifiers or tokens, or unredacted support/incident records.

Do not include real credentials in screenshots, Markdown, code comments, sample `.env` files, test fixtures, curl commands, terminal output, or commit messages.

### 3. Approved secret storage and configuration
- Developers keep local credentials in ignored files such as `.env` / `.env.local` or in an approved local secret store.
- Commit `.env.example` (and equivalent templates) containing only descriptive variable names and clearly fake placeholders. Never copy a real `.env` into a template.
- Production and staging secrets must be injected at runtime from the deployment platform's secret manager or protected environment configuration.
- Frontend code and browser-delivered bundles must never contain server-side secrets. Public client configuration must be explicitly classified as public.
- Use least privilege, separate credentials per environment and service, avoid sharing personal credentials, and rotate credentials on a defined schedule and immediately after suspected exposure.
- Keep signing keys, encryption keys, and certificates with private material outside source control and restrict access.

### 4. Git hygiene and ignore policy
Maintain and review `.gitignore` rules for:
- `.env` and `.env.*`, while explicitly allowing safe templates such as `!.env.example`.
- Private keys, credential files, service-account files, certificates with private material, and local secret-store exports.
- Local databases, database dumps, logs, temporary files, model caches, and generated artifacts that may contain sensitive data.

Ignore rules do not protect files that are already tracked. Verify repository tracking and staged changes. Never rely on deleting a sensitive file in a later commit to make an earlier exposure safe.

### 5. Commit and pull-request security gate
Before every commit, contributors must:
1. Review `git status` and inspect the full staged diff with `git diff --cached`.
2. Review staged filenames and file contents for secrets, confidential information, personal data, and accidental generated files.
3. Run a secret scanner (Gitleaks or an equivalent approved tool) against the staged changes.
4. Confirm no local environment files, credentials, private keys, database dumps, sensitive logs, or real user data are staged.
5. Run applicable tests and resolve all security-check failures before committing.

Do not blindly stage all files. Do not bypass hooks, scanners, CI checks, or branch protections. Pull requests must pass automated secret scanning and require maintainer review before protected-branch merges.

### 6. Exposure response
If a secret is committed, pushed, included in a PR, or otherwise exposed:
1. Assume it is compromised, regardless of whether the commit is public or private.
2. Immediately revoke or rotate the credential with its issuer. Rotation is mandatory; deleting the file or rewriting Git history does not invalidate the old credential.
3. Privately notify the repository maintainer/security owner. Never repeat the secret in an issue, chat, commit, log, or incident report.
4. Coordinate removal from repository history where appropriate, and assess forks, clones, CI logs, build artifacts, caches, releases, and deployments.
5. Document the incident using redacted details, verify the replacement credential is stored safely, and restore/verify all security controls.

### 7. Ownership and enforcement
The maintainer owns repository security policy, protected-branch settings, scanner configuration, and exception approval. Exceptions must be explicit, narrowly scoped, documented, and must never permit real credentials or confidential data to be committed. AI coding agents and contributors must follow the same controls and must not weaken them without maintainer approval.

### 8. Recommended implementation checklist
- Add and maintain `.gitignore` rules and a safe `.env.example`.
- Add Gitleaks (or an equivalent secret scanner) as a local pre-commit check and CI pull-request check.
- Protect `main` and release branches; require CI checks and maintainer approval.
- Keep deployment secrets in the hosting provider's secret manager.
- Add a security section to the contributor guide explaining how to report accidental exposure privately.

### 9. HTTP API trust boundary (v0.3.0)

- **By default the API has no authentication**, and it has no authorization (roles) at all. Bind to loopback (the default) or a trusted network; do not expose it publicly. Optional API keys arrived in v3.3.0 (section 20). Every later note that says there is no authentication describes the default, with `INFERX_API_KEY_AUTH` off.
- Requests cannot select a model, load or unload models, or run code; unknown JSON fields are rejected.
- Prompts and generated text are never written to logs or error bodies; request IDs from clients are validated before use.
- Inputs are bounded (prompt length, output tokens, body size) and concurrency/waiting is bounded per process. A per-key rate limit exists when API keys are on (section 20); per-user quotas arrive with identity (v4.0).

### 10. Model control and run history (v1.0.0 Plan A)

- `POST /v1/model/load|unload` are disabled by default (`INFERX_MODEL_CONTROL_ENABLED=false`) because the API has no authentication; enable them only when the API is reachable solely by trusted local users.
- Run history stores configuration, timings, token counts and an environment snapshot. It never stores prompts, generated text or token IDs; deletion is by API (`DELETE /v1/runs/{id}`) or by removing the SQLite files. The database lives in git-ignored `backend/data/`. Background benchmark jobs (v1.1.0) hold only counts, the label and IDs in memory; they never hold prompt text, and a running job can be cancelled by anyone who can reach the API (there is still no authentication).

### 11. Frontend (v1.0.0 Plan C)

- **No secrets in the bundle.** Everything under `VITE_*` is embedded in the shipped JavaScript. Only `VITE_DEMO_MODE` and `VITE_API_BASE_URL` are read; neither is secret. Never put a key, token or password in a `VITE_*` variable.
- **Demo and live never mix.** Demo mode is chosen only by the build/run variable `VITE_DEMO_MODE=true`; in live mode an unreachable backend shows an error and never substitutes sample data. Demo data carries a persistent banner and a `demo` badge on every number.
- **Text-only rendering.** API strings (model ID, error messages) are rendered as text; `dangerouslySetInnerHTML` is banned by lint and a test feeds an `<img onerror>` payload through the UI.
- **Same-origin only.** The backend has no CORS configuration, so the browser must reach the API on the same origin (dev proxy or a production reverse proxy). Do not add a wildcard CORS policy to work around this; the API has no authentication until later releases.
- **Dependencies:** `package-lock.json` is committed and CI uses `npm ci`; production licenses are listed in `docs/frontend.md`.

### 12. Playground, visualizer and benchmark UI (v1.0.0 Plan D)

- **Prompt and output stay in memory.** They are not written to `localStorage`, `sessionStorage`, cookies, URLs or console output; the tokenize query is not retained beyond the view. A test asserts storage and cookies after a full run. The backend never stores text either (runs and benchmarks hold config, token counts, offsets and metrics only).
- **Text-only rendering.** Streamed tokens, token pieces, error messages and benchmark labels are rendered as text (`white-space: pre-wrap` for output); tests feed `<img onerror>` payloads through every surface. Model output is never interpreted as Markdown or HTML.
- **Token pieces** returned by `/v1/tokenize` are the caller's own text echoed back; they are not logged or stored.
- **Benchmarks** run on the server and cannot be cancelled; the API still has no authentication, so a user who can reach it can start one. Keep it on loopback or a trusted network.

### 13. Experiments UI (v2.0.0 Plan D)

- **No prompt kept by the UI.** A repeat experiment's prompt is read once at submit and sent; the form and the run panel clear the field immediately, and the text is never placed in React Query keys or cache, storage, URLs, logs or error messages (tests inspect the cache keys and the rejected error). A wrong prompt on rerun shows a fixed message and nothing about the input. The backend stores a SHA-256 and the length only (a database, WAL and log byte scan found neither prompt used in the real-model run).
- **Text-only rendering.** Experiment names, questions, warnings and labels are rendered as text; tests feed `<img onerror>` payloads and very long strings through the form, list and results view.
- **Reports are downloads, not pages.** Markdown and HTML reports are produced by the backend (every dynamic string escaped; HTML has no script or external resource, `nosniff`, and a CSP of `default-src 'none'`) and saved through a short-lived Blob URL; the app never renders them.
- **Still no authentication.** Anyone who can reach the API can create, run, cancel and delete experiments, and a run holds the single model slot. Keep it on loopback or a trusted network.

### 14. Engine capabilities (v2.1.0)

- **The engine is configuration, not input.** `INFERX_ENGINE` is read at startup from the environment; no request can choose or change the engine, and an unknown value stops startup.
- **`unsupported_capability` never echoes input.** The message lists only the names of the controls (for example `top_k, seed`), never prompt text or values; the check runs before the request queue and before any state or storage change, so a rejected request cannot hold a slot or leave a record.
- **Capabilities are declared, not discovered from model files.** A new adapter must pass the shared contract suite; an adapter that claims a capability it does not honour is a defect caught by that suite, not a feature flag.

### 15. Evaluation datasets (v2.2.0)

- **Dataset text is untrusted and never persisted.** Prompts, references and generated outputs exist only in the request body, the in-memory dataset and the running job. They are not written to the database, logs, exports or error messages; a record keeps scores, counts, timings, failure codes and SHA-256 hashes (application tests check the stored record and the logs for a marker; the v2.2.0 real-model run also scans the database file, its WAL and the exports, see [v2.2.0-verification.md](v2.2.0-verification.md)).
- **Bounded.** `INFERX_EVAL_MAX_ITEMS`, `INFERX_EVAL_MAX_DATASET_BYTES` and a dataset-route body cap are checked before anything runs; `invalid_dataset` messages carry line numbers and fixed text only.
- **No code execution.** A dataset is parsed as JSON data; nothing in it is evaluated, and evaluators are fixed deterministic functions chosen by name.
- **Frontend.** The page clears pasted text once the server accepts the job (kept after a rejection so it can be corrected) and never places it in query keys, caches, storage or URLs.
- **Still no authentication.** Anyone who can reach the API can start evaluations; a run holds the single model slot. Keep it on loopback or a trusted network. Licence and provenance are supplier-stated and unverified.

### 16. Observability (v2.2.1)

- **Operational data only.** The registry holds counts, durations, closed or templated labels and stable error codes. Prompts, datasets, references, generated text, raw URL paths, query strings, request headers and model-controlled strings are never metric names, labels, events or log fields (tests send marker strings through generate, stream, benchmark, evaluation, a label, an `X-Request-ID`, an unknown path and a query string, then scan the summary, the events, the logs and the exports for them; see [v2.2.1-verification.md](v2.2.1-verification.md)).
- **Bounded.** A fixed catalogue; labels outside a closed set become `other`; `route` and `error_code` are capped at 64 distinct values; failures live in a ring buffer (`INFERX_EVENT_BUFFER_SIZE`, 10 to 2000) and the events route returns at most 200. Memory cannot grow with traffic or with attacker-chosen paths.
- **Never breaks a request.** A registry failure is caught, counted in `internal_errors` and logged once per exception type with the type name only.
- **Uvicorn's own access log is separate.** `uvicorn` prints the raw request line, including the URL path and query string, to its own access log. INFERX's `http_request` line never contains them (it logs the route template only). If URLs could be sensitive, run `uvicorn --no-access-log`.
- **Read-only, process-local, not persisted.** Two GET routes; the figures reset on restart and say so.
- **Still no authentication.** Anyone who can reach the API can read the metrics and the recent failure events (request IDs, routes, status codes and error codes, no content). Keep it on loopback or a trusted network.

### 19. Standalone benchmark worker (v2.3.2)

- **A second trust boundary: worker to API.** In `remote` mode a worker process, possibly on another machine, talks to the API over HTTP with a shared bearer token (`INFERX_WORKER_TOKEN`, at least 32 characters, environment only). The token is compared by digest in constant time, never logged, never in an error, a response, the OpenAPI document or a metric label; the worker refuses plain `http://` to a non-loopback host unless told to accept the risk. A missing and a wrong token get the same fixed 401, and failures are counted (`worker_auth_failures_total`), not described.
- **The prompt leaves the API in one place only:** the response to a claim request. It is never stored, logged or listed; the worker list, the job routes and the metrics show no prompt. A test scans the database, API logs, public routes and the worker's own output for a marker string.
- **The token holder is trusted.** INFERX validates a result's shape, size and identity (counts, model, revision, prompt hash) and replaces the record's ID and time, but cannot tell a fabricated measurement from a real one. A stolen token means fabricated results and the ability to read each prompt of the next jobs. Rotate by restarting both sides.
- **Prompts travel in clear text over plain HTTP.** Fine on loopback; otherwise put TLS in front.
- **Internal routes exist only in `remote` mode** and are hidden from the OpenAPI document (their route templates still appear in the open observability metrics). They are bounded: 16 workers, 4 MiB on the result route, a closed set of fields.
- **No sandbox.** A worker runs with its own privileges. Stale attempts are rejected by ID, so a worker that was given up on cannot add a second record.
- **Still no user authentication or tenant isolation** (v3.3, v4.0).

### 18. PostgreSQL (v2.3.1)

- **The database URL is a secret.** It can hold a password. It is read from the environment only, and an unsupported or unreachable URL stops with a fixed message: the URL, host, user and password are never in an error, a log line or a response (tested with a marker password and an unreachable host). Pydantic validation errors would print a rejected value, so the URL is checked in the engine builder, not in `Settings`.
- **Same privacy rule.** No table has a column for prompt or generated text; a test scans every row of every table on PostgreSQL after real runs.
- **CI uses trust authentication** for its throwaway service container (no password anywhere in the workflow). Never use that for a real database.
- **No new network surface.** The API is a client of the database; INFERX opens no new port.
- **Still no multi-tenant isolation or authentication** (v3.3 and v4.0).

### 17. Benchmark worker process (v2.3.0)

- **New trust boundary: API to worker.** The worker is a child process the API starts itself (`spawn`) and talks to over an anonymous in-memory pipe. There is no listening port, no worker credential and nothing on the network. It runs with the API's own privileges, so it is a crash boundary, **not a sandbox**.
- **The prompt crosses only that pipe.** It is never written to the database, logs, a file or a metric. The job table has no text column (a test pins the column list), the worker logs only the allow-listed fields, and a marker-string test checks the database files, API responses and logs.
- **Messages are fixed.** The pipe carries a task, a cancel, and heartbeats, progress counts, a record or a stable error code back. The API treats anything it cannot read as an internal error and never echoes worker text: a reported code is kept only if it looks like one of our codes (lower-case letters, digits and underscores, at most 64 characters), otherwise it becomes `internal_error`. Messages are Python pickles, so the API trusts its own child process (same code, same privileges); this is another reason the worker is not a sandbox.
- **No orphan.** If the API dies the worker sees the pipe close and exits at once; on shutdown the API cancels, waits the grace period and kills.
- **Bounded.** One job at a time, bounded attempts, a heartbeat timeout and a job time limit, so a stuck or looping worker cannot hold the model forever.
- **Still no authentication.** Anyone who can reach the API can start a benchmark job.

### 20. API keys (v3.3.0, off by default)

- `INFERX_API_KEY_AUTH=true` requires a key on every HTTP route except `/health` and the worker routes, which keep `INFERX_WORKER_TOKEN`. A route added later is closed without further work.
- Keys are made and revoked only by `python -m app.bootstrap.keys_cli` on the server; no route can create one. A key is shown once. The database holds its SHA-256, never the key; a fast hash is enough because the secret is 256 random bits.
- Every refusal reads the same (401), the request body is not read, and neither keys nor hashes are logged. The access log records the key's non-secret id.
- If the key store cannot be read the API answers 503: it fails closed.
- The rate limit is per key, in one process's memory, and resets on restart. Failed attempts are counted, not limited; they can push older events out of the in-memory failure list.
- **Not covered:** TLS (put it in front; otherwise the key travels in clear text), users, roles, tenant isolation (all keys share all data), an audit log of key administration. A stream or job already running is not stopped when its key is revoked.
