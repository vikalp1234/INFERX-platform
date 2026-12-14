"""Methodology-first experiment reports as Markdown or one self-contained HTML document.

Pure functions. Both formats are rendered from the same block list so they cannot drift.
Every dynamic string is escaped for its format; the HTML has inline CSS only (no scripts, no
external resources). Reports state what was measured and how; they never rank, compare or draw
conclusions.
"""

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.application.use_cases.get_experiment_results import ExperimentResults, PointResult
from app.domain.benchmarks.benchmark import MetricSummary
from app.domain.benchmarks.statistics import MIN_SAMPLES

NOT_SIGNIFICANCE = "Comparisons in this report are not statistical significance tests."
_METRIC_TITLES = (
    ("ttft_ms", "Time to first token (ms)"),
    ("tpot_ms", "Time per output token (ms)"),
    ("total_ms", "Total generation time (ms)"),
)


@dataclass(frozen=True)
class _Block:
    kind: str  # h1 | h2 | p | quote | ul | table
    text: str = ""
    items: tuple[str, ...] = ()
    header: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()


def render_markdown(results: ExperimentResults) -> str:
    return "\n".join(_markdown(b) for b in _blocks(results)).rstrip() + "\n"


def render_html(results: ExperimentResults) -> str:
    title = f"INFERX experiment report: {results.experiment.name}"
    body = "\n".join(_html(b) for b in _blocks(results))
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{html.escape(title)}</title>\n<style>{_CSS}</style>\n</head>\n"
        f"<body>\n{body}\n</body>\n</html>\n"
    )


_CSS = (
    "body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;"
    "color:#1a1a1a;line-height:1.5}"
    "table{border-collapse:collapse;margin:.5rem 0 1rem;font-size:.9rem}"
    "th,td{border:1px solid #bbb;padding:.25rem .5rem;text-align:left}"
    "th{background:#f0f0f0}.quote{white-space:pre-wrap;border-left:4px solid #bbb;"
    "padding-left:.75rem;margin:.5rem 0}"
)


# ---- format renderers -------------------------------------------------------------------------


_MD_SPECIAL = "\\`*[]<>|~&"


def _md_escape(text: str) -> str:
    """Flatten to one line and neutralise inline and line-start Markdown syntax."""
    flat = " ".join(text.split())
    out: list[str] = []
    for i, ch in enumerate(flat):
        intraword = (
            ch == "_" and 0 < i < len(flat) - 1 and flat[i - 1].isalnum() and flat[i + 1].isalnum()
        )
        out.append("\\" + ch if (ch in _MD_SPECIAL or ch == "_") and not intraword else ch)
    escaped = "".join(out)
    if re.match(r"([-+#>]|\d+[.)](\s|$))", escaped):
        escaped = "\\" + escaped
    return escaped


def _markdown(block: _Block) -> str:
    if block.kind == "h1":
        return f"# {_md_escape(block.text)}\n"
    if block.kind == "h2":
        return f"## {_md_escape(block.text)}\n"
    if block.kind == "p":
        return f"{_md_escape(block.text)}\n"
    if block.kind == "quote":
        lines = block.text.splitlines() or [""]
        return "\n".join(f"> {_md_escape(line)}" if line.strip() else ">" for line in lines) + "\n"
    if block.kind == "ul":
        return "\n".join(f"- {_md_escape(item)}" for item in block.items) + "\n"
    head = "| " + " | ".join(_md_escape(h) for h in block.header) + " |"
    rule = "|" + "|".join(" --- " for _ in block.header) + "|"
    rows = ["| " + " | ".join(_md_escape(c) for c in row) + " |" for row in block.rows]
    return "\n".join([head, rule, *rows]) + "\n"


def _html(block: _Block) -> str:
    esc = html.escape
    if block.kind == "h1":
        return f"<h1>{esc(block.text)}</h1>"
    if block.kind == "h2":
        return f"<h2>{esc(block.text)}</h2>"
    if block.kind == "p":
        return f"<p>{esc(block.text)}</p>"
    if block.kind == "quote":
        return f'<div class="quote">{esc(block.text)}</div>'
    if block.kind == "ul":
        return "<ul>\n" + "\n".join(f"<li>{esc(i)}</li>" for i in block.items) + "\n</ul>"
    head = "".join(f"<th>{esc(h)}</th>" for h in block.header)
    rows = "\n".join(
        "<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in block.rows
    )
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{rows}\n</tbody>\n</table>"


# ---- content ----------------------------------------------------------------------------------


def _num(value: float | int | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _metric_cells(summary: MetricSummary) -> tuple[str, ...]:
    cells = [str(summary.n), _num(summary.min), _num(summary.mean), _num(summary.median)]
    for key in ("p50", "p95", "p99"):
        result = summary.percentiles[key]
        cells.append(
            _num(result.value)
            if result.value is not None
            else f"insufficient samples (needs {MIN_SAMPLES[key]})"
        )
    cells.append(_num(summary.max))
    cells.append("n/a" if summary.outliers is None else str(summary.outliers))
    return tuple(cells)


def _resource_cells(point: PointResult) -> tuple[str, ...]:
    r = point.record.resources
    if r is None:
        return (point.label, "not captured", "", "", "", "", "")
    error = f" (sampler error: {r.error})" if r.error else ""
    return (
        point.label,
        f"{r.samples} samples every {r.interval_ms} ms{error}",
        f"{_num(r.process_cpu_percent_mean)} / {_num(r.process_cpu_percent_max)}",
        f"{_num(r.process_rss_mb_start)} / {_num(r.process_rss_mb_max)} / "
        f"{_num(r.process_rss_mb_end)}",
        _num(r.system_cpu_percent_mean),
        f"{_num(r.system_ram_available_mb_min)} of {_num(r.system_ram_total_mb)}",
        f"{r.cpu_count} CPUs; gpu: {r.gpu}",
    )


def _unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _blocks(results: ExperimentResults) -> list[_Block]:
    e, run, points = results.experiment, results.run, results.points
    records = [p.record for p in points]
    first = records[0] if records else None
    protocol = (first.protocol_version if first else None) or "not recorded"
    interval = first.resources.interval_ms if first and first.resources else None
    sampling = (
        f"Process and system CPU and memory were sampled every {interval} ms during the "
        "measured runs only (warm-ups excluded). CPU is a percentage of one core, so a value "
        "above 100% means more than one core was busy. GPU is not captured."
        if interval is not None
        else "Resource sampling was not captured for these points. GPU is not captured."
    )
    method = [
        f"Benchmark protocol: {protocol} (see docs/benchmark-protocol.md).",
        f"Experiment kind: {e.kind}. Each point runs {e.warmup_runs} warm-up run(s), "
        f"which are discarded, then {e.measured_runs} measured run(s), requested.",
        "Timings are adapter-observed with a monotonic clock: they include tokenization and "
        "exclude queue wait. They are not client-observed latencies.",
        f"Percentiles use {results.percentile_method}. p50 needs at least {MIN_SAMPLES['p50']} "
        f"samples, p95 at least {MIN_SAMPLES['p95']} and p99 at least {MIN_SAMPLES['p99']}; "
        "below that the report says 'insufficient samples'. n counts observations that have a "
        "value for the metric. Outliers are counted (1.5 x IQR rule), never removed.",
        sampling,
        f"Run {run.run_id} started {run.created_at.isoformat()}; status {run.status}; "
        f"{run.points_done} of {run.points_planned} planned points completed.",
    ]
    if e.kind == "context_sweep":
        method.append(
            f"Sweep prompts are synthetic: the filler sentence ({e.sweep_filler_version}) is "
            "repeated up to the target token count using this model's tokenizer, so observed "
            "prompt tokens can be slightly below the target. KV-cache sizes are derived from "
            "model configuration at prompt tokens plus max_new_tokens; they are not measured."
        )
    blocks = [
        _Block("h1", f"INFERX experiment report: {e.name}"),
        _Block("h2", "Methodology"),
        _Block("ul", items=tuple(method)),
        _Block("h2", "Question"),
        _Block("quote", e.question),
        _Block("h2", "Environment"),
    ]
    if first is None:
        blocks.append(_Block("p", "No points were recorded."))
    else:
        env = [f"model: {first.model_id}", f"revision: {first.revision}"]
        env += [f"{k}: {v}" for k, v in sorted(first.environment.items())]
        blocks.append(_Block("ul", items=tuple(env)))
    blocks += [
        _Block("h2", "Generation configuration"),
        _Block(
            "ul",
            items=tuple(
                f"{k}: {'not set' if v is None else v}" for k, v in sorted(e.config.items())
            ),
        ),
        _Block("h2", "Results"),
    ]
    if not points:
        blocks.append(_Block("p", "No points were recorded."))
    else:
        blocks.append(
            _Block(
                "table",
                header=(
                    "point",
                    "status",
                    "observed prompt tokens",
                    "target",
                    "early stops",
                    "KV cache bytes (derived)",
                ),
                rows=tuple(
                    (
                        p.label,
                        p.record.status,
                        str(p.record.prompt_tokens),
                        "n/a" if p.target_prompt_tokens is None else str(p.target_prompt_tokens),
                        f"{p.early_stop_runs} of {len(p.record.observations)}",
                        "n/a"
                        if p.kv_cache_estimate_bytes is None
                        else f"{p.kv_cache_estimate_bytes} (derived)",
                    )
                    for p in points
                ),
            )
        )
        for key, title in _METRIC_TITLES:
            blocks.append(_Block("p", title))
            blocks.append(
                _Block(
                    "table",
                    header=(
                        "point",
                        "n",
                        "min",
                        "mean",
                        "median",
                        "p50",
                        "p95",
                        "p99",
                        "max",
                        "outliers",
                    ),
                    rows=tuple((p.label, *_metric_cells(p.record.summaries[key])) for p in points),
                )
            )
    blocks.append(_Block("h2", "Resources"))
    if not points:
        blocks.append(_Block("p", "No points were recorded."))
    else:
        blocks.append(
            _Block(
                "table",
                header=(
                    "point",
                    "sampling",
                    "process CPU mean / max (% of one core)",
                    "process RSS start / max / end (MB)",
                    "system CPU mean (%)",
                    "lowest available RAM (MB)",
                    "machine",
                ),
                rows=tuple(_resource_cells(p) for p in points),
            )
        )
    blocks.append(_Block("h2", "Warnings and failures"))
    blocks.append(
        _Block("ul", items=results.warnings) if results.warnings else _Block("p", "No warnings.")
    )
    limitations = _unique([lim for r in records for lim in r.limitations])
    blocks += [
        _Block("h2", "Limitations"),
        _Block("ul", items=(*limitations, NOT_SIGNIFICANCE)),
    ]
    return blocks
