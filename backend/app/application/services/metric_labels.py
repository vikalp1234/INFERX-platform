"""Safe values for metric labels, and the one place inference outcomes become metrics."""

from app.application.ports.outbound.metrics import MetricsPort


def safe_error_code(raw: object) -> str:
    """Only INFERX's own short string codes become labels; anything else is ``internal_error``
    (a foreign exception's ``code`` may be an int such as an HTTP status, or free text)."""
    if isinstance(raw, str) and 0 < len(raw) <= 64:
        return raw
    return "internal_error"


def record_inference(
    metrics: MetricsPort,
    kind: str,
    outcome: str,
    error_code: object = None,
    ttft_ms: float | None = None,
    total_ms: float | None = None,
    output_tokens: int | None = None,
) -> None:
    """Count one inference and, when it produced timings, observe them. Numbers only."""
    code = "none" if outcome != "failed" else safe_error_code(error_code)
    metrics.increment("inference_total", {"kind": kind, "outcome": outcome, "error_code": code})
    if ttft_ms is not None:
        metrics.observe("ttft_ms", ttft_ms, {"kind": kind})
    if total_ms is not None:
        metrics.observe("total_ms", total_ms, {"kind": kind})
    if output_tokens is not None:
        metrics.observe("output_tokens", output_tokens, {"kind": kind})
