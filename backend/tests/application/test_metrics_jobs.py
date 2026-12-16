import threading
import time

from app.application.services.evaluation_jobs import EvaluationJobs
from tests.application.evaluation_fixtures import CONFIG as EVAL_CONFIG
from tests.application.evaluation_fixtures import dataset
from tests.application.evaluation_fixtures import make as make_eval
from tests.application.test_benchmark_jobs import CONFIG, wait_for
from tests.application.test_benchmark_jobs import make as make_bench
from tests.fakes.recording_metrics import RecordingMetrics


def test_terminal_statuses_counted_once_per_job_kind():
    m = RecordingMetrics()
    jobs, *_ = make_bench(metrics=m)
    started = jobs.start("hello", CONFIG, 0, 1, None)
    wait_for(jobs, started.job_id, {"completed"})
    assert m.count("jobs_total", kind="benchmark", status="completed") == 1

    runner, *_ = make_eval()
    ejobs = EvaluationJobs(runner, metrics=m)
    done = ejobs.start(dataset("a"), "contains", EVAL_CONFIG, None)
    deadline = time.monotonic() + 3
    while (
        ejobs.get(done.job_id).status not in ("completed", "failed") and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    assert m.count("jobs_total", kind="evaluation", status="completed") == 1
    assert m.count("jobs_total", kind="benchmark", status="completed") == 1  # unchanged
    assert threading.active_count() >= 1
