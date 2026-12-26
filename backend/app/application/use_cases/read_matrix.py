"""A stored matrix plus per-variant speed verdicts against its float32 reference.

Both are computed on read from the stored benchmark records; nothing about them is stored.
Medians are cheap and always given. Verdicts (the v3.2.0 ``judge_metric``, default tolerance)
are computed only once the matrix has stopped, so reading it does not load the machine while
variants are being measured. Total time is not judged between outputs of different lengths: a
variant that stops early is not faster.
"""

import statistics
from collections.abc import Mapping
from dataclasses import dataclass

from app.application.dto.matrix import ACTIVE_MATRIX_STATUSES, MatrixRecord, settled
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.matrix_repository import MatrixRepository
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.benchmarks.regression import METRICS, MetricJudgement, judge_metric
from app.domain.exceptions import MatrixNotFoundError

TOLERANCE_PERCENT = 5.0


@dataclass(frozen=True)
class MatrixReport:
    record: MatrixRecord
    speed: Mapping[str, tuple[MetricJudgement, ...]]  # precision -> verdicts vs the reference
    medians: Mapping[str, Mapping[str, float | None]]  # precision -> metric -> median
    lengths_differ: Mapping[str, bool]  # precision -> outputs not the reference's length


def _median(record: BenchmarkRecord, metric: str) -> float | None:
    values = [v for o in record.observations if (v := getattr(o, metric)) is not None]
    return statistics.median(values) if values else None


def _same_length(a: BenchmarkRecord, b: BenchmarkRecord) -> bool:
    lengths = {o.output_tokens for o in a.observations}
    return len(lengths) == 1 and lengths == {o.output_tokens for o in b.observations}


class ReadMatrix:
    def __init__(self, matrices: MatrixRepository, benchmarks: BenchmarkRepository) -> None:
        self._matrices = matrices
        self._benchmarks = benchmarks

    def execute(self, matrix_id: str) -> MatrixReport:
        record = self._matrices.get(matrix_id)
        if record is None:
            raise MatrixNotFoundError("matrix not found")
        return self.report(settled(record))

    def report(self, record: MatrixRecord) -> MatrixReport:
        measured: dict[str, BenchmarkRecord] = {}
        for variant in record.variants:
            if variant.status == "completed" and variant.benchmark_id is not None:
                found = self._benchmarks.get(variant.benchmark_id)
                if found is not None:
                    measured[variant.precision] = found
        medians = {p: {m: _median(r, m) for m in METRICS} for p, r in measured.items()}
        speed: dict[str, tuple[MetricJudgement, ...]] = {}
        differ: dict[str, bool] = {}
        reference = measured.get(record.variants[0].precision) if record.variants else None
        if reference is not None:
            for precision, candidate in measured.items():
                if candidate is reference:
                    continue
                differ[precision] = not _same_length(reference, candidate)
                if record.status in ACTIVE_MATRIX_STATUSES:
                    continue
                speed[precision] = tuple(
                    judge_metric(
                        name,
                        [getattr(o, name) for o in reference.observations],
                        [getattr(o, name) for o in candidate.observations],
                        TOLERANCE_PERCENT,
                    )
                    for name in METRICS
                    if not (name == "total_ms" and differ[precision])
                )
        return MatrixReport(record, speed, medians, differ)
