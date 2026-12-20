"""A real standalone worker process for tests: ``python -m tests.fakes.remote_worker_entry``.

Settings come from INFERX_* environment variables; the fake model's delay from
FAKE_GENERATE_DELAY_S. Uses the real worker program with a fake engine.
"""

import os

from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.bootstrap.worker_cli import main
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution


def factory():
    spec = Settings(_env_file=None).to_model_spec()
    execution = FakeModelExecution(
        generate_delay_s=float(os.environ.get("FAKE_GENERATE_DELAY_S", "0"))
    )
    execution.load(spec)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), spec), "fake", "1"


if __name__ == "__main__":
    raise SystemExit(main(settings=Settings(_env_file=None), measurer_factory=factory))
