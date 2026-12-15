# Evaluation protocol `inferx-eval-1` (v2.2.0)

An evaluation runs every item of a dataset through the loaded model once and scores each output against the item's reference with one deterministic evaluator. **A score describes this evaluator on this dataset with this configuration, and nothing more.** It is not a general quality claim, and the evaluators are lexical: none understands meaning.

## Procedure

1. The capability guard runs first: the engine must support `token_timings` and every control the request uses (otherwise 422 `unsupported_capability`, nothing starts).
2. The dataset (JSON Lines, below) is parsed and validated in memory. A bad dataset is rejected whole with 422 `invalid_dataset` before anything runs.
3. The job takes the single exclusive slot shared with benchmark jobs and experiment runs (429 `overloaded` if busy).
4. Items run sequentially, in file order, one generation each, through the same lifecycle path as the playground (the model is `busy`, so it cannot be unloaded mid-run). No warm-up, no repeats: latencies are single observations, not benchmark statistics.
5. Each output is scored; then the output text is discarded. One item failing (for example `inference_failed`) is recorded with its failure code and the run continues. If the model is no longer loaded the job ends `failed`.
6. Cancel is cooperative: it takes effect before the next item and keeps the partial record, marked `cancelled` and incomplete.

## Dataset format

One JSON object per line with string fields `prompt` and `reference`; extra fields are ignored. Blank lines and a leading BOM are skipped. Limits (all checked before anything runs): `INFERX_EVAL_MAX_ITEMS` (default 100) items, `INFERX_EVAL_MAX_DATASET_BYTES` (default 1,048,576) bytes, and `INFERX_MAX_PROMPT_CHARS` per prompt and per reference. Error messages carry line numbers and fixed text, never dataset content. Supplier-stated **provenance** is required for a pasted dataset: name, source and licence (1 to 200 characters each); INFERX stores them as given and does not verify them. The record also carries the SHA-256 of the supplied text and the item count. The bundled sample `sample-arithmetic-v1` (20 synthetic arithmetic questions, project-authored, same licence as this repository) is for trying the page out only.

## Normalisation and evaluators

Both texts are normalised first: Unicode NFKC, case-folded, whitespace collapsed to single spaces, stripped. An empty normalised reference never scores.

| Evaluator (version) | Score | Limitations |
|---|---|---|
| `exact_match` (1) | 1.0 if the normalised output equals the reference, else 0.0 | extra words or punctuation score 0.0; a correct answer worded differently scores 0.0 |
| `contains` (1) | 1.0 if the normalised reference occurs in the normalised output | a long output that mentions the reference among wrong claims scores 1.0; a synonym scores 0.0 |
| `token_f1` (1) | word-level F1 over the multiset of whitespace-separated tokens | rewards shared words, not meaning or order; 0.0 when either side is empty |

## What is stored, and what never is

Stored (table `evaluation_runs`, see [data-model.md](data-model.md)): label, status, model id and revision, evaluator name and version, dataset provenance and SHA-256, the generation config, per item the score, failure code, token counts, TTFT, total time and the SHA-256 of the output, the summary, the environment snapshot and the protocol limitations.

**Never stored, logged, exported or returned after the request that supplied it:** the dataset text, any prompt, any reference, any generated text. Jobs are in memory; only the finished record is persisted. A server restart loses a running job (there is no stale "running" row).

## Aggregates and denominators

All means are over **scored** items only; the failure count is always shown beside them. If every item failed, `score_mean` and `pass_rate` are `null` (shown as "—"), never 0. `pass_rate` is the fraction of scored items with score 1.0. TTFT and total-time percentiles use the same method and minimum-sample rules as [the benchmark protocol](benchmark-protocol.md) (p50 needs 5 scored items, p95 needs 20, p99 needs 100; otherwise `null` with `insufficient_samples`). Latencies are measured server-side with the monotonic clock around the generation; TTFT is the time to the first output token.

## Comparability

`GET /v1/evaluations/compare?a=&b=` refuses with 422 `evaluations_not_comparable` unless both records are complete, ran the same dataset (SHA-256) and the same evaluator and evaluator version. When it compares, it reports means and B-minus-A deltas for score, pass rate, TTFT and total time (never significance) and warns, in fixed text, when the model, revision, config, environment, engine or protocol version differ or items failed.

## Reproducing a result

Re-run with the same dataset file (check its SHA-256), the same evaluator version, model revision and generation config, and a seed if the engine supports one. Output can still differ across hardware and library versions even with a seed, so a re-run is a check, not a guarantee.

## Responsibility for datasets

The dataset licence shown is whatever the supplier stated. INFERX does not verify it. Do not paste confidential or personal data: it is sent to the server and held in memory for the run, though never stored or logged.
