"""Named baselines: a name that points at one completed benchmark record.

A baseline never points at a missing record: whenever baselines are read, one whose record has
been deleted is removed and treated as not found.
"""

import re
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.dto.baseline import Baseline
from app.application.ports.outbound.baseline_repository import BaselineRepository
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.domain.exceptions import (
    BaselineNotFoundError,
    BenchmarkNotCompletedError,
    BenchmarkNotFoundError,
    InvalidBenchmarkConfigError,
    OverloadedError,
)

MAX_BASELINES = 100
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _now() -> datetime:
    return datetime.now(UTC)


class ManageBaselines:
    def __init__(
        self,
        benchmarks: BenchmarkRepository,
        baselines: BaselineRepository,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._benchmarks = benchmarks
        self._baselines = baselines
        self._clock = clock

    def put(self, name: str, benchmark_id: str) -> Baseline:
        if not _NAME.fullmatch(name):
            raise InvalidBenchmarkConfigError("baseline name is not valid")
        record = self._benchmarks.get(benchmark_id)
        if record is None:
            raise BenchmarkNotFoundError("benchmark not found")
        if record.status != "completed":
            raise BenchmarkNotCompletedError("only a completed benchmark can be a baseline")
        if self._baselines.get(name) is None and self._baselines.count() >= MAX_BASELINES:
            self.list()  # drops baselines whose record is gone
            if self._baselines.count() >= MAX_BASELINES:
                raise OverloadedError("too many baselines")
        baseline = Baseline(name, benchmark_id, self._clock())
        self._baselines.put(baseline)
        return baseline

    def get(self, name: str) -> Baseline:
        baseline = self._baselines.get(name)
        if baseline is None or self._benchmarks.get(baseline.benchmark_id) is None:
            if baseline is not None:
                self._baselines.delete(name)
            raise BaselineNotFoundError("baseline not found")
        return baseline

    def list(self) -> list[Baseline]:
        alive = []
        for baseline in self._baselines.list():
            if self._benchmarks.get(baseline.benchmark_id) is None:
                self._baselines.delete(baseline.name)
            else:
                alive.append(baseline)
        return alive

    def delete(self, name: str) -> None:
        if not self._baselines.delete(name):
            raise BaselineNotFoundError("baseline not found")
