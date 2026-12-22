"""A stored matrix plus per-variant speed verdicts against its float32 reference.

The verdicts are computed on read from the stored benchmark records with the v3.2.0 method
(``judge_metric``, default tolerance); nothing about them is stored.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from app.application.dto.matrix import MatrixRecord, settled
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.matrix_repository import MatrixRepository
from app.domain.benchmarks.regression import METRICS, MetricJudgement, judge_metric
from app.domain.exceptions import MatrixNotFoundError

TOLERANCE_PERCENT = 5.0


@dataclass(frozen=True)
class MatrixReport:
    record: MatrixRecord
    speed: Mapping[str, tuple[MetricJudgement, ...]]  # precision -> verdicts vs the reference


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
        reference_variant = record.variants[0] if record.variants else None
        reference = (
            None
            if reference_variant is None or reference_variant.benchmark_id is None
            or reference_variant.status != "completed"
            else self._benchmarks.get(reference_variant.benchmark_id)
        )  # fmt: skip
        speed: dict[str, tuple[MetricJudgement, ...]] = {}
        if reference is not None:
            for variant in record.variants[1:]:
                if variant.status != "completed" or variant.benchmark_id is None:
                    continue
                candidate = self._benchmarks.get(variant.benchmark_id)
                if candidate is None:
                    continue
                speed[variant.precision] = tuple(
                    judge_metric(
                        name,
                        [getattr(o, name) for o in reference.observations],
                        [getattr(o, name) for o in candidate.observations],
                        TOLERANCE_PERCENT,
                    )
                    for name in METRICS
                )
        return MatrixReport(record, speed)
