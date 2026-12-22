"""Entry point of the benchmark worker process (composition root for the child).

The API starts this through ``SubprocessBenchmarkWorker``. The child builds its own engine,
loads the pinned model, measures one task and exits. It never touches the database.
"""

import sys
from multiprocessing.connection import Connection

from app.adapters.outbound.worker.child import serve
from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.request_context import request_id_var
from app.application.services.precision_probe import PrecisionAwareProbe
from app.application.services.resource_sampler import ResourceSampler
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.infrastructure.config.settings import Settings
from app.infrastructure.observability.logging import configure_logging
from app.infrastructure.runtime.psutil_resource_probe import PsutilResourceProbe
from app.infrastructure.runtime.system_environment_probe import SystemEnvironmentProbe

EXECUTION_LABEL = "worker_process"


class _WorkerProbe:
    """The usual environment facts, plus where the measuring happened."""

    def __init__(self, inner: EnvironmentProbePort) -> None:
        self._inner = inner

    def snapshot(self) -> dict[str, str]:
        return {**self._inner.snapshot(), "execution": EXECUTION_LABEL}


class _Scoped:
    """Runs the measurer with the API request's ID, so API and worker logs line up."""

    def __init__(self, inner: BenchmarkWorkerPort) -> None:
        self._inner = inner

    def run(
        self, task: BenchmarkTask, cancel=None, on_progress=None, on_attempt=None, on_output=None
    ):  # type: ignore[no-untyped-def]
        token = request_id_var.set(task.request_id)
        try:
            return self._inner.run(task, cancel, on_progress, None, on_output)
        finally:
            request_id_var.reset(token)


def precision_to_load(task_precision: str | None, configured: str) -> str:
    """A task that names a precision gets exactly it; otherwise the server's configured one."""
    return configured if task_precision is None else task_precision


def main(conn: Connection, settings: Settings) -> None:
    configure_logging(settings.log_level, sys.stderr)

    def factory(task: BenchmarkTask) -> BenchmarkWorkerPort:
        from app.bootstrap.container import _build_execution  # container imports this module

        execution = _build_execution(settings)
        spec = settings.to_model_spec()
        # a failure here is reported to the API as model_load_failed
        execution.load(spec, precision_to_load(task.precision, settings.model_precision))
        caps = execution.capabilities()
        probe = _WorkerProbe(
            PrecisionAwareProbe(
                SystemEnvironmentProbe(settings.device, caps.engine, caps.engine_version), execution
            )
        )
        sampler = ResourceSampler(PsutilResourceProbe(), settings.resource_sample_interval_ms)
        return _Scoped(MeasureBenchmark(execution, probe, spec, sampler=sampler))

    serve(conn, factory, settings.worker_heartbeat_s)
