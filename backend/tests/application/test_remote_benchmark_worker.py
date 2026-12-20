import threading

from app.application.dto.worker_view import WorkerInfo
from app.application.services.remote_benchmark_worker import RemoteBenchmarkWorker
from app.application.services.retrying_benchmark_worker import RetryingBenchmarkWorker
from app.application.services.worker_broker import WorkerBroker
from tests.application.test_worker_broker import SPEC, TASK, claim_soon, config, real_record


def test_the_retrying_wrapper_retries_a_lost_first_attempt_on_the_remote_worker():
    broker = WorkerBroker(config(), SPEC)
    worker_id = broker.register(
        WorkerInfo("w", "fake", "1", SPEC.model_id, SPEC.revision)
    ).worker_id
    seen, out = [], {}

    def run():
        out["record"] = RetryingBenchmarkWorker(RemoteBenchmarkWorker(broker), 2).run(
            TASK, threading.Event(), None, seen.append
        )

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    claim_soon(broker, worker_id)  # take the first attempt and then say nothing: it is lost
    second = claim_soon(broker, worker_id, tries=40)
    broker.submit_result(worker_id, second.attempt_id, real_record())
    thread.join(5)
    assert seen == [1, 2] and out["record"].status == "completed"
