import random
from dataclasses import replace
from datetime import UTC, datetime

from app.domain.benchmarks.benchmark import BenchmarkObservation, BenchmarkRecord

WHEN = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
MARKER = "REGRESSION-PROMPT-MARKER-3e8b"


def observation(i: int, total_ms: float, tps: float | None = 100.0) -> BenchmarkObservation:
    return BenchmarkObservation(i, 5, total_ms / 4, 5.0, tps, total_ms, (1, 2, 3, 4, 5))


def record(benchmark_id: str, center: float = 100.0, n: int = 20, seed: int = 1, **over):
    rng = random.Random(seed)  # noqa: S311 - test data only
    observations = tuple(observation(i, center + rng.uniform(-5, 5)) for i in range(n))
    base = BenchmarkRecord(
        benchmark_id=benchmark_id,
        created_at=WHEN,
        label=None,
        status="completed",
        error_code=None,
        model_id="m/id",
        revision="r" * 40,
        prompt_tokens=7,
        config={"max_new_tokens": 5, "temperature": 0.0},
        warmup_runs=1,
        measured_runs=n,
        observations=observations,
        environment={"engine": "fake", "device": "cpu"},
        limitations=(),
        protocol_version="v2",
        prompt_sha256="a" * 64,
        prompt_chars=11,
    )
    return replace(base, **over)
