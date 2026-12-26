import contextlib
import threading
import time
from datetime import UTC, datetime

import pytest

from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.services.precision_matrices import PrecisionMatrices
from app.domain.exceptions import (
    InvalidBenchmarkConfigError,
    MatrixLimitError,
    MatrixNotFoundError,
    MatrixUnavailableError,
    OverloadedError,
    RequestCancelledError,
    WorkerFailedError,
)
from app.domain.inference.generation import GenerationConfig
from tests.application.regression_fixtures import MARKER, record
from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository

CONFIG = GenerationConfig(max_new_tokens=8)


class FakeRunner:
    """Stands in for RunBenchmark: one scripted benchmark per precision."""

    def __init__(self, ids=None, script=None, hook=None, gate=None):
        self.calls, self.ids, self.script = [], ids or {}, script or {}
        self.hook, self.gate, self.validated = hook, gate, 0

    def hold(self, cancel=None):
        return contextlib.nullcontext()

    def validate(self, *args, **kwargs):
        self.validated += 1

    def execute(self, prompt, config, warmup, measured, label, cancel=None, on_progress=None,
                tag=None, on_attempt=None, precision="checkpoint",
                on_output=None, held=False):  # fmt: skip
        self.calls.append(precision)
        if self.gate is not None:
            self.gate.wait(5)
        if self.hook is not None:
            self.hook(precision)
        step = self.script.get(precision, "completed")
        if isinstance(step, Exception):
            raise step
        if on_output is not None and precision in self.ids:
            on_output(*self.ids[precision])
        failed = step == "failed"
        return record(
            f"b-{precision}",
            status=step,
            error_code="worker_crashed" if failed else None,
            environment={"precision": precision, "resolved_dtype": f"{precision}-resolved"},
        )


def build(runner, enabled=True, repo=None, slot=None):
    repo = repo or InMemoryMatrixRepository()
    service = PrecisionMatrices(
        runner, repo, slot or ExclusiveJobSlot(), enabled,
        clock=lambda: datetime(2026, 12, 22, 12, 0, tzinfo=UTC),
    )  # fmt: skip
    return service, repo


def run(service, precisions=("bfloat16", "int8_dynamic"), prompt="hello", **over):
    view = service.start(prompt, over.pop("config", CONFIG), 1, 5, None, list(precisions))
    assert service.wait_idle(10)
    return service.get(view.matrix_id)


def test_variants_run_in_order_with_float32_first_and_get_agreement_numbers():
    runner = FakeRunner(
        ids={
            "float32": ((1, 2, 3, 4), True),
            "bfloat16": ((1, 2, 3, 4), True),
            "int8_dynamic": ((1, 2, 9, 4), False),
        }
    )
    service, _ = build(runner)
    result = run(service)
    assert runner.calls == ["float32", "bfloat16", "int8_dynamic"]
    assert result.status == "completed" and runner.validated >= 1
    by = {v.precision: v for v in result.variants}
    assert by["float32"].agreement is None and by["float32"].deterministic is True
    assert by["bfloat16"].agreement.exact_match is True
    assert by["int8_dynamic"].agreement.common_prefix_tokens == 2
    assert by["int8_dynamic"].agreement.position_agreement == 0.75
    assert by["int8_dynamic"].deterministic is False
    assert by["bfloat16"].benchmark_id == "b-bfloat16"
    assert by["bfloat16"].resolved_dtype == "bfloat16-resolved"


def test_a_failed_variant_does_not_stop_the_others():
    runner = FakeRunner(script={"bfloat16": WorkerFailedError("model_load_failed")})
    result = run(build(runner)[0])
    by = {v.precision: v for v in result.variants}
    assert by["bfloat16"].status == "failed" and by["bfloat16"].error_code == "model_load_failed"
    assert by["bfloat16"].benchmark_id is None
    assert by["int8_dynamic"].status == "completed" and result.status == "completed"
    assert runner.calls == ["float32", "bfloat16", "int8_dynamic"]


def test_a_variant_whose_record_failed_is_reported_with_its_code():
    result = run(build(FakeRunner(script={"int8_dynamic": "failed"}))[0])
    by = {v.precision: v for v in result.variants}
    assert (
        by["int8_dynamic"].status == "failed" and by["int8_dynamic"].error_code == "worker_crashed"
    )


def test_a_failed_reference_fails_the_matrix_and_skips_the_rest():
    runner = FakeRunner(script={"float32": WorkerFailedError("model_load_failed")})
    result = run(build(runner)[0])
    assert result.status == "failed" and result.error_code == "model_load_failed"
    assert [v.status for v in result.variants] == ["failed", "skipped", "skipped"]
    assert runner.calls == ["float32"]


def test_cancel_keeps_finished_variants_and_skips_the_rest():
    holder = {}
    ready = threading.Event()

    def hook(precision):
        if precision == "bfloat16":
            ready.wait(5)  # the matrix id is known once start() has returned
            holder["service"].cancel(holder["id"])

    runner = FakeRunner(script={"bfloat16": RequestCancelledError("stopped")}, hook=hook)
    service, _ = build(runner)
    holder["service"] = service
    view = service.start("hello", CONFIG, 1, 5, None, ["bfloat16", "int8_dynamic"])
    holder["id"] = view.matrix_id
    ready.set()
    assert service.wait_idle(10)
    result = service.get(view.matrix_id)
    assert result.status == "cancelled"
    assert [v.status for v in result.variants] == ["completed", "cancelled", "skipped"]
    assert runner.calls == ["float32", "bfloat16"]


def test_a_second_matrix_is_refused_while_one_runs_and_the_slot_is_freed_after():
    gate = threading.Event()
    service, _ = build(FakeRunner(gate=gate))
    first = service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    with pytest.raises(OverloadedError):
        service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    gate.set()
    assert service.wait_idle(10)
    assert service.get(first.matrix_id).status == "completed"
    service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    assert service.wait_idle(10)


def test_a_disabled_service_refuses_with_matrix_unavailable():
    service, _ = build(FakeRunner(), enabled=False)
    with pytest.raises(MatrixUnavailableError):
        service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])


@pytest.mark.parametrize(
    "config",
    [
        GenerationConfig(max_new_tokens=8, temperature=0.7, seed=1),
        GenerationConfig(max_new_tokens=8, temperature=0.7, top_k=5),
        GenerationConfig(max_new_tokens=8, temperature=0.7, top_p=0.9),
        GenerationConfig(max_new_tokens=8, repetition_penalty=1.2),
        GenerationConfig(max_new_tokens=8, seed=3),
    ],
)
def test_sampling_is_refused_because_agreement_needs_greedy_decoding(config):
    service, _ = build(FakeRunner())
    with pytest.raises(InvalidBenchmarkConfigError):
        service.start("hello", config, 1, 5, None, ["bfloat16"])


@pytest.mark.parametrize("precisions", [[], ["bfloat16", "bfloat16"], ["float32"], ["fp8"]])
def test_bad_precision_lists_are_refused_before_anything_runs(precisions):
    runner = FakeRunner()
    service, _ = build(runner)
    with pytest.raises(InvalidBenchmarkConfigError):
        service.start("hello", CONFIG, 1, 5, None, precisions)
    assert runner.calls == []


def test_the_store_holds_numbers_and_codes_never_the_prompt():
    runner = FakeRunner(ids={"float32": ((7, 8, 9), True), "bfloat16": ((7, 8, 9), True)})
    service, repo = build(runner)
    result = run(service, ["bfloat16"], prompt=MARKER)
    stored = repr(repo.get(result.matrix_id)) + repr(result)
    assert MARKER not in stored and "(7, 8, 9)" not in stored
    assert result.prompt_chars == len(MARKER) and len(result.prompt_sha256) == 64


def test_unknown_matrix_raises_not_found():
    service, _ = build(FakeRunner())
    with pytest.raises(MatrixNotFoundError):
        service.get("nope")
    with pytest.raises(MatrixNotFoundError):
        service.cancel("nope")


def test_too_many_stored_matrices_is_refused():
    service, repo = build(FakeRunner())
    from tests.contract.matrix_repository_contract import matrix

    for i in range(50):
        repo.save(matrix(f"old{i}", "completed"))
    with pytest.raises(MatrixLimitError):
        service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])


def test_recover_marks_matrices_a_previous_process_left_running_as_interrupted():
    service, repo = build(FakeRunner())
    from tests.contract.matrix_repository_contract import matrix

    repo.save(matrix("stale", "running"))
    assert service.recover_interrupted() == 1
    assert repo.get("stale").status == "failed" and repo.get("stale").error_code == "interrupted"


def test_a_persistence_outage_does_not_fail_the_matrix():
    repo = InMemoryMatrixRepository(fail=True)
    service, _ = build(FakeRunner(), repo=repo)
    view = service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    assert service.wait_idle(10)
    assert service.get(view.matrix_id).status == "completed"


def test_cancel_all_stops_a_running_matrix():
    gate = threading.Event()
    runner = FakeRunner(gate=gate)
    service, _ = build(runner)
    view = service.start("hello", CONFIG, 1, 5, None, ["bfloat16", "int8_dynamic"])
    time.sleep(0.05)
    service.cancel_all()
    gate.set()
    assert service.wait_idle(10)
    assert service.get(view.matrix_id).status == "cancelled"


def test_a_stored_interrupted_matrix_is_read_back_with_settled_variants():
    from dataclasses import replace

    from app.application.dto.matrix import VariantResult
    from tests.contract.matrix_repository_contract import matrix

    service, repo = build(FakeRunner())
    stored = matrix("old", "running")
    stored = replace(
        stored,
        variants=(
            stored.variants[0],
            VariantResult("bfloat16", "running", None, None, None, None, None),
            VariantResult("float16", "pending", None, None, None, None, None),
        ),
    )
    repo.save(stored)
    service.recover_interrupted()
    shown = service.get("old")
    assert [v.status for v in shown.variants] == ["completed", "failed", "skipped"]
    assert [m.status for m in service.list() if m.matrix_id == "old"] == ["failed"]
    assert [v.status for m in service.list() if m.matrix_id == "old" for v in m.variants] == [
        "completed", "failed", "skipped",
    ]  # fmt: skip
