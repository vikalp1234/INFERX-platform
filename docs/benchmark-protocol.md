# INFERX benchmark protocol `inferx-bench-1`

Applies to every benchmark started on v2.0.0-line builds (`protocol_version: "inferx-bench-1"` on the record). Records created by v1.x have no protocol version and are shown as "legacy basic benchmark". A change to any rule below creates a new protocol version.

A benchmark is **a controlled repetition of one prompt under one configuration on one machine**. It is a measurement tool for learning and comparison, not a certification.

## Procedure (in order)

1. **Validate** before touching the model: prompt length, `max_new_tokens`, `warmup_runs` 0–5, `measured_runs` 1–200, label.
2. **Hold the model** for the whole run: one admission slot and the model's `busy` state, so nothing else runs and the model cannot be unloaded mid-run.
3. **Tokenize once** to record `prompt_tokens`.
4. **Warm-up runs** (`warmup_runs`): executed and **discarded**; they are not in the observations.
5. **Measured runs** (`measured_runs`), strictly sequential, same prompt, same generation config and seed handling every time.
6. **Store** the record with every raw observation (including per-token offsets); percentiles are derived from these on read.

## What is timed

Timings are adapter-observed with a monotonic clock (`perf_counter_ns`).

- **TTFT** = time from the start of the run (includes tokenization) to the first output token (excludes queue wait).
- **TPOT** = (last token time − first token time) / (output tokens − 1); **decode TPS** = (output tokens − 1) / (last − first). Both are `null` for a one-token run, never zero.
- **Total** = start to last token.
- Transformers exposes no separate prefill timer, so none is claimed.

## What is recorded

Model ID and pinned revision, prompt token count, **prompt identity as SHA-256 and character count (never the text)**, full generation config, warm-up and requested measured counts, every observation, an environment snapshot (versions, device), the protocol version and the limitations list.

## Failures and cancellation

A failed generation stops the benchmark; the record is stored as `failed` with the observations gathered so far and the error code. A cancelled benchmark (background job) stops before the next generation and is stored as `cancelled` with its partial observations. Neither is silently retried or dropped, and compare warns that such records are incomplete.

## Statistics

- Basic summary per metric over non-null values: `n`, `min`, `mean`, `median`, `max`.
- **Percentile method:** linear interpolation between order statistics ("type 7"): for sorted values `x[0..n-1]` the position is `h = (n−1)·p`, interpolating between `x[floor(h)]` and `x[floor(h)+1]`.
- **Minimum samples (n = non-null values of that metric):**

  | Percentile | Needs n ≥ |
  |---|---|
  | p50 | 5 |
  | p95 | 20 |
  | p99 | 100 |

  Below the minimum the value is `null` with `reason: "insufficient_samples"` and the required n. A percentile is never guessed or extrapolated. Every percentile result carries its sample count and the method name.
- **Outliers:** the count of values outside `[Q1 − 1.5·IQR, Q3 + 1.5·IQR]` (same quartile method), reported only for n ≥ 8. Outliers are **reported, never removed**; raw data is never dropped.

## Comparability

Two benchmarks are like-for-like only if the protocol version, model revision, generation config, prompt (by hash), prompt token count and environment match and neither is failed or cancelled. Compare reports means and deltas and states each difference as a warning (for example "protocol version differs between the two benchmarks", "prompt differs between the two benchmarks (hash)"). **It never claims statistical significance** and a large delta between two runs of a few repetitions is not evidence of a difference.

## Limitations

Single process, sequential runs on one machine; no resource capture yet; timings are adapter-observed and exclude queue wait; the environment can change between runs (thermal state, other processes) and is only partly captured; percentiles of small samples are not shown by design; a CPU result says nothing about GPU behaviour.
