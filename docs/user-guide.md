# INFERX v1.0.0 user guide

INFERX v1.0.0 is a **learning and measurement tool for local or trusted use**. It has no authentication by default and is not production-ready (that is v4.0.0).

**Access keys (optional, unreleased v3.3.0 line).** When the server runs with `INFERX_API_KEY_AUTH=true`, the app asks for an access key. The key is kept only while the page is open, so reloading asks again. See [API keys](../README.md#api-keys) for how to create one.

## Starting it

1. Backend (from `backend/`): `uv sync --extra ml`, then
   `INFERX_MODEL_CONTROL_ENABLED=true uv run uvicorn app.main:app --timeout-graceful-shutdown 10` (load the model from the UI) or
   `INFERX_AUTOLOAD_MODEL=true uv run uvicorn app.main:app --timeout-graceful-shutdown 10` (load at startup). The flag bounds how long Ctrl+C waits for open streams. The first load may download the approved model into your Hugging Face cache.
2. Frontend (from `frontend/`): `npm ci && npm run dev`, open http://localhost:5173.
3. **Demo mode** needs no backend: `VITE_DEMO_MODE=true npm run dev`. Every page then shows "Demo mode — sample data, not measurements" and every number carries a `demo` badge. Live mode never falls back to demo data: if the backend is down you see an error.

## What the badges mean

| Badge | Meaning |
|---|---|
| `measured` | observed by the backend while running the model |
| `derived` | computed from model configuration (for example the KV-cache size estimate) |
| `demo` | invented sample data, not a measurement |

`n/a` means the value does not exist (for example TPOT and decode TPS need at least two output tokens), never zero.

## Pages

**Overview** — model status, the latest runs (time, tokens, TTFT, TPOT, decode TPS, total) and a chart with a text alternative. A **System resources** card shows a snapshot of the server machine (process CPU as percent of one core, process memory, system CPU, available RAM; GPU is always "not captured"). It reads once when the page opens and again only when you press **Refresh**; it never polls. Definitions of each metric are at the bottom.

**Playground** — type a prompt, press **Generate** (or Ctrl+Enter), watch the reply stream in, press **Stop** to cancel. Settings: max new tokens (1–256), temperature (0 = greedy), top-k/top-p (only with temperature above 0), repetition penalty, seed. After the run you get TTFT, TPOT, decode TPS, total time (`measured`) and a KV-cache size estimate (`derived`). Prompts and replies stay in the page; they are not stored by the app or sent anywhere except to your backend for the request.

**Visualizer** — *Tokenization*: type text and see the model's real token pieces and ids (`·` space, `↵` newline, `→` tab; a multi-byte character may appear as `�` pieces because tokens can split inside a character). *Run timeline*: pick a run to see the time to first token and the interval between tokens, with a table equivalent. *KV cache*: the estimate for the last run you generated. *Prefill and decode*: a conceptual diagram labelled "Illustrative, not measured".

**Benchmarks** — run a small repeatable benchmark: warm-up runs (discarded, 0–5) and measured runs (1–20) of one prompt. It runs on the server as a background job, one at a time, with live progress (for example "2/5 measured runs"). **Cancel benchmark** stops it after the current generation finishes (at most a few seconds) and keeps the runs completed so far as a record with status `cancelled`. Closing or reloading the page does not stop it, and reopening the page shows the running benchmark again; a backend restart loses an in-flight job. Measured runs go up to 200. Each record follows the [benchmark protocol](benchmark-protocol.md) (`inferx-bench-2`) and shows the prompt's SHA-256 (the prompt text is never stored). You get n, min, mean, median and max per metric, plus **p50/p95/p99 only when there are enough samples** (p50 needs 5 runs, p95 needs 20, p99 needs 100; otherwise "insufficient samples" with how many are needed), the number of outliers (counted, never removed), the raw per-run values, the configuration, the environment, **what the machine was doing during the measured runs** (server process CPU as percent of one core, which can exceed 100, process memory including the loaded model, system CPU and lowest available RAM; sampled while the measured runs execute, GPU never measured) and the limitations. Records from earlier protocol versions say "Not captured by this protocol version"; older benchmarks are labelled "legacy basic benchmark". Compare two benchmarks to see means and deltas; read the warnings first (different config, model, a failed run, fewer than 3 runs). **Regression check:** select a record, save it under a name as a **baseline**, then check a later record against it. For each metric you see both medians, the difference, a 95% interval, the sample counts and a verdict (regression, improvement, no detectable change, or not enough data: at least 5 values per side). Records that measured different things (another model, prompt, config or token count, or one did not complete) are reported as not comparable with the reasons. Total time is not judged when the two produced different numbers of output tokens. The tolerance (default 5%) ignores differences smaller than that; with noisy CPU runs many real changes read "no detectable change", which is the honest answer. **Cost estimate:** enter your own hourly price and a three-letter currency label to get cost per million output tokens and per request, shown with the assumptions (one request at a time, machine busy all the time, no idle or load time) and the hardware it was measured on; it is an estimate. **Precision matrix:** pick a prompt and the precisions to compare (float32 is always run first as the reference); the server benchmarks each one after another, which takes minutes, and shows per precision the medians, a speed verdict against float32 and how far the output agrees with float32 on that prompt (identical, or the same first `k` tokens). Agreement on one prompt is not accuracy. A precision that cannot load shows its error code and the others still run; **Cancel matrix** keeps the finished ones. Speed verdicts appear when the matrix finishes; total time is not compared when a variant produced a different number of tokens. **Earlier matrices** reopens a stored one (a running one is picked up again after a reload) and **Delete matrix** removes it; at most 50 are kept. Regression checks, cost estimates and precision matrices are unavailable in demo mode. Export a record as CSV or JSON; delete a record with confirmation. Benchmarks cannot be run or deleted in demo mode.

**Experiments** — a saved question plus a measurement protocol. Pick a template: *Repeat a prompt* (one prompt measured up to 200 times; only its SHA-256 and length are stored, so to run it again you paste the same text again and it is checked against the stored hash) or *Context-length sweep* (the same measurement at several prompt lengths from 16 to 768 tokens, built from synthetic filler text with greedy decoding). **Run experiment** starts a background run; one run (or benchmark) at a time. Progress shows points done; **Cancel run** takes effect after the current generation, closing the page does not stop the run, and reopening it shows the running experiment. A percentile shows "insufficient samples" until there are enough runs (p50 ≥ 5, p95 ≥ 20, p99 ≥ 100); it is never guessed. Demo mode shows invented sample experiments, all badged `demo`, and cannot create, run, delete or download anything.

**Model registry** — the approved model with its pinned revision, load and unload. Controls need `INFERX_MODEL_CONTROL_ENABLED=true` on the backend and are disabled while the model is busy.

## Engines (v2.1.0)

The Model registry page has an **Engine** section: the engine's name and version and a table of what it supports ("Supported" / "Not supported"). When an engine does not support a control, that control is disabled on the Playground and Benchmark Lab with the reason "Not supported by the <name> engine.", and Run buttons are disabled when the engine lacks what they need. If the server does not report an engine (an older version), nothing is disabled and the page says "Engine not reported by this server." Demo mode shows a labelled demo engine.

## Evaluation (v2.2.0)

The **Evaluation** page scores the loaded model on a dataset. Choose the bundled arithmetic sample or paste your own JSON Lines (one object per line with `prompt` and `reference`) with its name, source and licence, pick an evaluator, and run. It runs in the background: progress shows item by item, Cancel stops before the next item, and reopening the page shows a job still running. Results show the mean score over scored items, how many failed, TTFT and total time, per-item rows and the dataset's SHA-256; JSON and Markdown downloads carry no text. Compare two evaluations of the same dataset and evaluator to see score and latency deltas.

How to read a score: it is how this evaluator rated this model's outputs on these items with this configuration. `exact_match` and `contains` are strict or lenient string checks, `token_f1` counts shared words; none understands meaning, so a correct paraphrase can score 0. A "—" means no item was scored (every item failed), not a score of zero. The 20-item sample is for trying the page, not a quality claim. Your dataset is held in server memory for the run and never stored or logged; only scores, timings and output hashes are kept. Demo mode shows invented records and cannot run.

## Observability (v2.2.1)

The **Observability** page shows what this server process has done since it started: queue depth and model state right now, request counts with the error rate and a status table, failed inferences by error code, latency and waiting tables, model load and unload timings, the most recent failed requests and the machine's resources. Press **Refresh metrics** to reload, or tick **Auto-refresh every 5 s** (off by default; it pauses while the tab is hidden).

How to read it: a figure such as "≤ 50 ms" is the upper bound of the histogram bucket that holds that quantile, so the real value is at or below it; "n/a (insufficient samples: 3 of 5 needed)" means there is not yet enough data to say anything, not that the value is zero. Figures reset when the server restarts and cover one process only. "aborted" requests are clients that went away before the response finished and are not counted as errors. The page's own requests (its polling and refresh) are counted like any other. A request ID in the failures table is the `X-Request-ID` you can find in the server log line; there is no page to look a run up by it. Demo mode shows invented figures with a label and cannot auto-refresh.

What it is not: not persisted, not a multi-server view, not an alerting system, and not a place to see prompts or generated text (none are ever collected).

## Limits and honest caveats

- Single process, one request at a time by default; extra requests wait briefly, then get "overloaded".
- Timings include tokenization and exclude queue wait; they are adapter-observed, not client-observed.
- Basic benchmarks are not a benchmark protocol: a few runs on one machine, no percentiles, no significance claims.
- Verified on CPU on macOS only (see [verification](v1.0.0-verification.md) for what was and was not checked).
