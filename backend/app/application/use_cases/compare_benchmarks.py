"""Compare two benchmark records by mean per metric, with explicit comparability warnings.

Reports means and deltas only. It never claims statistical significance.
"""

from dataclasses import dataclass

from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.domain.benchmarks.benchmark import BenchmarkRecord, same_output_length
from app.domain.exceptions import BenchmarkNotFoundError

_MIN_OBSERVATIONS = 3


@dataclass(frozen=True)
class MetricComparison:
    metric: str
    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    delta: float | None  # mean_b - mean_a
    delta_percent: float | None  # delta / mean_a * 100; None when mean_a is None or 0


@dataclass(frozen=True)
class BenchmarkComparison:
    a: str
    b: str
    metrics: tuple[MetricComparison, ...]
    warnings: tuple[str, ...]


OUTPUT_LENGTH_WARNING = "output token counts differ; total time is not like for like"


def _precision_differs(a: BenchmarkRecord, b: BenchmarkRecord) -> bool:
    first, second = a.environment.get("precision"), b.environment.get("precision")
    if first is None or second is None:
        # A record from before precision was recorded was measured in the checkpoint dtype.
        return (first or "checkpoint") != (second or "checkpoint")
    return (first, a.environment.get("resolved_dtype")) != (
        second,
        b.environment.get("resolved_dtype"),
    )


def comparison_warnings(a: BenchmarkRecord, b: BenchmarkRecord) -> tuple[str, ...]:
    """Fixed-text comparability warnings for two records (shared with the regression check)."""
    found: list[str] = []
    checks = (
        (a.model_id != b.model_id, "model differs between the two benchmarks"),
        (a.revision != b.revision, "model revision differs between the two benchmarks"),
        (a.prompt_tokens != b.prompt_tokens, "prompt token counts differ"),
        (dict(a.config) != dict(b.config), "generation config differs"),
        (dict(a.environment) != dict(b.environment), "environment differs"),
        (
            "engine" in a.environment
            and "engine" in b.environment
            and a.environment["engine"] != b.environment["engine"],
            "engine differs between the two benchmarks",
        ),
        (_precision_differs(a, b), "precision differs between the two benchmarks"),
        (
            bool(a.observations and b.observations)
            and not same_output_length(a.observations, b.observations),
            OUTPUT_LENGTH_WARNING,
        ),
        (a.measured_runs != b.measured_runs, "requested measured run counts differ"),
        (a.status == "failed", "benchmark A failed part-way; its observations are incomplete"),
        (b.status == "failed", "benchmark B failed part-way; its observations are incomplete"),
        (
            a.protocol_version != b.protocol_version,
            "protocol version differs between the two benchmarks",
        ),
        (
            a.prompt_sha256 is not None
            and b.prompt_sha256 is not None
            and a.prompt_sha256 != b.prompt_sha256,
            "prompt differs between the two benchmarks (hash)",
        ),
        (a.status == "cancelled", "benchmark A was cancelled; its observations are incomplete"),
        (b.status == "cancelled", "benchmark B was cancelled; its observations are incomplete"),
    )
    found.extend(message for condition, message in checks if condition)
    if min(len(a.observations), len(b.observations)) < _MIN_OBSERVATIONS:
        found.append(f"fewer than {_MIN_OBSERVATIONS} observations in at least one benchmark")
    return tuple(found)


class CompareBenchmarks:
    def __init__(self, repository: BenchmarkRepository) -> None:
        self._repository = repository

    def execute(self, a_id: str, b_id: str) -> BenchmarkComparison:
        a, b = self._get(a_id), self._get(b_id)
        sa, sb = a.summaries, b.summaries
        metrics = []
        for name in sa:
            mean_a, mean_b = sa[name].mean, sb[name].mean
            delta = None if mean_a is None or mean_b is None else mean_b - mean_a
            percent = None if delta is None or not mean_a else delta / mean_a * 100
            metrics.append(
                MetricComparison(name, sa[name].n, sb[name].n, mean_a, mean_b, delta, percent)
            )
        return BenchmarkComparison(a_id, b_id, tuple(metrics), comparison_warnings(a, b))

    def _get(self, benchmark_id: str) -> BenchmarkRecord:
        record = self._repository.get(benchmark_id)
        if record is None:
            raise BenchmarkNotFoundError("benchmark not found")
        return record
