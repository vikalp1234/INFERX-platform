# INFERX benchmark protocol `inferx-bench-2`

Applies to every benchmark started on v2.0.0-line builds after resource capture (`protocol_version: "inferx-bench-2"` on the record). Records created by v1.x have no protocol version and are shown as "legacy basic benchmark"; records created by the earlier v2.0.0-line protocol `inferx-bench-1` stay readable and have no resource data. A change to any rule below creates a new protocol version.

A benchmark is **a controlled repetition of one prompt under one configuration on one machine**. It is a measurement tool for learning and comparison, not a certification.

## Procedure (in order)

1. **Validate** before touching the model: prompt length, `max_new_tokens`, `warmup_runs` 0–5, `measured_runs` 1–200, label.
2. **Hold the model** for the whole run: one admission slot and the model's `busy` state, so nothing else runs and the model cannot be unloaded mid-run.
3. **Tokenize once** to record `prompt_tokens`.
4. **Warm-up runs** (`warmup_runs`): executed and **discarded**; they are not in the observations.
5. **Measured runs** (`measured_runs`), strictly sequential, same prompt, same generation config and seed handling every time.
6. **Sample resources** (new in `inferx-bench-2`): while the measured runs execute (warm-ups excluded), a background thread reads process and machine resources every `INFERX_RESOURCE_SAMPLE_INTERVAL_MS` (default 200; `0` turns sampling off; otherwise 50-5000). One sample is taken when the window opens and one when it closes, so even a run shorter than the interval has at least two. Only a reduced summary is stored, never a time series.
7. **Store** the record with every raw observation (including per-token offsets); percentiles are derived from these on read.

## What is timed

Timings are adapter-observed with a monotonic clock (`perf_counter_ns`).

- **TTFT** = time from the start of the run (includes tokenization) to the first output token (excludes queue wait).
- **TPOT** = (last token time − first token time) / (output tokens − 1); **decode TPS** = (output tokens − 1) / (last − first). Both are `null` for a one-token run, never zero.
- **Total** = start to last token.
- Transformers exposes no separate prefill timer, so none is claimed.

## What is recorded

Model ID and pinned revision, prompt token count, **prompt identity as SHA-256 and character count (never the text)**, full generation config, warm-up and requested measured counts, every observation, an environment snapshot (versions, device, CPU count, total RAM), the resource summary, the protocol version and the limitations list.

## Resources during the measured runs

`resources` on the record (or `null` when sampling was off, when sampling failed before the first sample, or for records of earlier protocol versions, shown as "not captured by this protocol version"):

| Field | Meaning |
|---|---|
| `interval_ms`, `samples` | sampling interval and number of samples taken |
| `process_cpu_percent_mean` / `_max` | CPU of the **server process** as **percent of one core**: 100 = one core fully busy, and it can exceed 100 when several threads are busy. `null` when there was no usable CPU sample |
| `process_rss_mb_start` / `_max` / `_end` | resident memory of the server process in MB (1 MB = 1024² bytes); includes the loaded model weights |
| `system_cpu_percent_mean` | machine-wide CPU use |
| `system_ram_total_mb`, `system_ram_available_mb_min` | machine RAM and its lowest available value during the window |
| `cpu_count` | logical CPUs |
| `gpu` | always `"not captured"`: GPU metrics are not measured |
| `error` | exception type name only, if sampling failed part-way; values from the samples gathered so far are kept |

Example `resources` from one ad hoc 120-run benchmark on the development machine (MacBook-class Apple silicon, 8 CPUs, 8 GB RAM, CPU inference, SmolLM2-360M-Instruct; a single measurement, not a benchmark result):

```json
{"interval_ms": 200, "samples": 248, "process_cpu_percent_mean": 197.5, "process_cpu_percent_max": 220.2,
 "process_rss_mb_start": 1128.8, "process_rss_mb_max": 1129.0, "process_rss_mb_end": 1120.9,
 "system_cpu_percent_mean": 23.7, "system_ram_total_mb": 8192.0, "system_ram_available_mb_min": 2107.5,
 "cpu_count": 8, "gpu": "not captured", "error": null}
```

Interpretation rules: CPU is averaged over each interval, so very short bursts between samples are not seen; the first CPU reading of a window covers whatever happened before it and is discarded. Sampling is itself a small amount of work on another thread; its effect on timings is measured, not assumed zero (see the verification record). A probe failure never fails or alters the benchmark; sampler threads are daemon threads and always stopped on completion, failure or cancel.

`GET /v1/system/resources` serves a point-in-time snapshot with the same units (two reads 0.1 s apart so the CPU percentages are real).

## Failures and cancellation

A failed generation stops the benchmark; the record is stored as `failed` with the observations gathered so far and the error code. A cancelled benchmark (background job) stops before the next generation and is stored as `cancelled` with its partial observations. Neither is silently retried or dropped, and compare warns that such records are incomplete.

**Standalone worker (v2.3.2).** With `INFERX_BENCHMARK_EXECUTION=remote` a benchmark job runs on a worker you started yourself. Its record carries `execution: remote_worker` and `worker: <name>` in `environment`, so compare flags a difference from in-process or child-process records. The worker keeps its model loaded between jobs, so the first measured run is not a cold start; warm-ups apply as before. Time and the record ID are the API's, not the worker's clock. A lost or stale attempt is discarded and never merged into a record. The API checks a record's shape and identity (counts, model and revision, prompt hash) but not that the numbers are true: the token holder is trusted.

**Worker process (v2.3.0).** A benchmark job measures in a fresh child process that loads the pinned model, runs the same procedure and exits. Its record carries `execution: worker_process` in `environment`, and resource figures describe that process. If the worker itself dies or goes silent, the attempt is discarded and the job retries from zero (bounded); samples from a failed attempt are never merged into a record. The first measured run in a fresh process can differ from one in a long-running API; warm-ups apply as before. Compare reports `environment differs` when one record ran in a worker and the other in-process, so such pairs are not like-for-like by default.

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

## Experiments

An experiment (v2.0.0 Plan C) uses this protocol unchanged for every point; it adds structure around it, not new measurements.

- **Point.** One benchmark record (warm-up runs discarded, then the measured runs, resources sampled over the measured runs only), tagged with the experiment, run and point index. Points of a run execute sequentially in one background thread; the model is held for each point as for any benchmark. Timing is per generation, so the bookkeeping between points (storing the record, updating the run row) is outside every measurement.
- **`repeat`.** One point: the same prompt measured `measured_runs` times. The experiment stores the prompt's SHA-256; a rerun must send text with the same hash.
- **`context_sweep`.** One point per target prompt length from `{16, 32, 64, 128, 256, 512, 768}` tokens, ascending. Prompts are **synthetic**: the sentence "The quick brown fox jumps over the lazy dog while the sun sets behind the quiet hills." (`sweep-filler-1`) is repeated word by word, and for each target the longest word count whose text tokenizes to at most the target with the loaded model's tokenizer is used (binary search). The observed token count is recorded and can be below the target (a tokenizer that merges words), and a point whose observed count differs from its target is flagged. Generation is greedy with a fixed `max_new_tokens` (default 16) so output length is controlled where the model allows it; a point where some runs stop early (`output_tokens < max_new_tokens`) is flagged so length effects are not mixed with early stops. Sweep prompts are not real-world text; latency at a given length depends on the content as well as the length.
- **KV-cache estimate.** `2 x layers x kv_heads x head_dim x dtype_bytes x tokens` at observed prompt tokens plus `max_new_tokens`: **derived from the model configuration, never measured** (see the KV-cache estimator); the actual allocator use differs.
- **Failures and cancellation.** A cancelled point is stored with its observations so far and later points do not run; a failed point stops the run and earlier points are kept. A restart loses an in-flight run (it becomes `failed` / `interrupted`).
- **Reports** state the protocol, the timing boundaries, the sampling interval, the percentile method and minimum sample sizes before any number, then the question, environment, configuration, per-point statistics, resources, warnings and limitations. They never rank points or state conclusions, and they say that comparisons are not statistical significance tests. A difference between two points of a sweep is a difference between those measurements, not evidence of a cause.

## Comparability

Two benchmarks are like-for-like only if the protocol version, model revision, generation config, prompt (by hash), prompt token count and environment match and neither is failed or cancelled. Compare reports means and deltas and states each difference as a warning (for example "protocol version differs between the two benchmarks", "prompt differs between the two benchmarks (hash)"). **It never claims statistical significance** and a large delta between two runs of a few repetitions is not evidence of a difference.

## Regression checks (v3.2.0)

A saved baseline and a later record can be compared metric by metric with a **bootstrap difference of medians, percentile interval**: the median of each side, the difference (candidate minus baseline), and a 95% interval from 2000 resamples of each side's raw observations (with replacement), taking the 2.5th and 97.5th percentiles (type 7) of the resampled differences. The random generator has a fixed seed, so a result can be reproduced. At least 5 non-null values per side are needed; below that the verdict is `insufficient_data`. `regression` or `improvement` is reported only when the whole interval lies on one side of zero and the difference is at least the tolerance (default 5% of the baseline median). Records are judged only when model, revision, prompt hash, generation config and prompt token count match and both completed. Total time gets no verdict unless every run of both records produced the same number of tokens, because a run that stops early is not faster; with sampled (temperature above 0) runs of varying length it is therefore not judged. The verdict describes the two samples; it does not say why they differ, and runs taken at different times on a busy machine are not independent of machine load. Cost estimates use the mean decode rate and mean total time of a record and a price you enter, under stated assumptions.

## Precision and the precision matrix (v3.2.1)

Records made from v3.2.1 carry `precision` (requested) and `resolved_dtype` (what the weights are) in `environment`; compare and the regression check report a difference as a warning, not a block, because comparing precisions is the point. **Records from earlier versions have neither: they were measured in the checkpoint's own dtype (bfloat16 for SmolLM2-360M).** A precision matrix runs float32 first, then each chosen precision, with the same prompt, config, warm-ups and measured runs, greedy decoding only, each in a fresh worker process. Agreement is token-by-token against float32 on that one prompt; it is not accuracy or quality. INT8 uses PyTorch's eager dynamic quantization of `Linear` layers, which PyTorch has deprecated in favour of `torchao`; it is CPU only.

## Limitations

Single process, sequential runs on one machine; resource capture is process and machine CPU and memory only (no GPU, disk or network, no time series); timings are adapter-observed and exclude queue wait; the environment can change between runs (thermal state, other processes) and is only partly captured; percentiles of small samples are not shown by design; a CPU result says nothing about GPU behaviour.

## Changes from `inferx-bench-1`

- Adds resource sampling during the measured runs (a background thread; summary stored as `resources`).
- The limitations list gains the sampling line (or says sampling was off).
- The environment snapshot gains `cpu_count` and `ram_total_mb`.
- Statistics, percentile rules, outlier rules, procedure steps 1-5 and failure handling are unchanged. Comparing an `inferx-bench-1` record with an `inferx-bench-2` record shows the existing "protocol version differs" warning.

## Dependencies

Resource reads use [psutil](https://github.com/giampaolo/psutil) (BSD-3-Clause), imported only by `backend/app/infrastructure/runtime/psutil_resource_probe.py` and `system_environment_probe.py`.

## v2.1.0 note: engine identity

The environment snapshot of new records gains `engine` and `engine_version` (for example `transformers` and its installed version). The protocol version is unchanged (`inferx-bench-2`): timing boundaries and statistics are the same. Comparing two benchmarks from different engines adds the warning "engine differs between the two benchmarks" (in addition to "environment differs"); records from before v2.1.0 lack the keys and never trigger it. Each engine's timing boundaries are documented with its adapter; an engine that cannot provide per-token timings is rejected for benchmarks (`unsupported_capability`) rather than measured differently.
