import copy
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.adapters.worker_messages import decode_record, decode_task, encode_record, encode_task
from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.experiment_tag import ExperimentTag
from app.application.services.worker_broker import ClaimedTask
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.domain.benchmarks.resources import ResourceSummary
from app.domain.exceptions import InvalidWorkerMessageError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "MESSAGE-MARKER-7c2f"
TASK = BenchmarkTask(
    "hello world", GenerationConfig(max_new_tokens=3), 1, 3, "lab-1", None, "rid-1"
)
WHEN = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
RESOURCES = ResourceSummary(
    200, 4, 10.5, 20.0, 100.0, 120.5, 110.0, 30.0, 8000.0, 4000.0, 8, "not captured", None
)


def real(task=TASK):
    execution = FakeModelExecution()
    execution.load(SPEC)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC).run(task)


def wire(record):
    return json.loads(json.dumps(encode_record(record)))  # through real JSON, as on the network


def decode(data, task=TASK, **over):
    args = dict(spec=SPEC, max_output_tokens=256, benchmark_id="api-id", created_at=WHEN)
    return decode_record(data, task, **{**args, **over})


def test_a_record_round_trips_exactly():
    full = real()
    cases = [
        full,
        replace(full, resources=RESOURCES),
        replace(
            full, status="failed", error_code="inference_failed", observations=full.observations[:1]
        ),
        replace(full, status="cancelled", observations=()),
    ]
    for record in cases:
        got = decode(wire(record))
        assert got == replace(record, benchmark_id="api-id", created_at=WHEN)


def test_none_metrics_survive_the_round_trip():
    record = real(replace(TASK, config=GenerationConfig(max_new_tokens=1)))
    assert record.observations[0].tpot_ms is None
    task = replace(TASK, config=GenerationConfig(max_new_tokens=1))
    assert decode(wire(record), task).observations[0].tpot_ms is None


def test_task_round_trips_and_repr_hides_the_prompt():
    tagged = replace(TASK, tag=ExperimentTag("e1", "r1", 2, "pt", 123))
    claimed = ClaimedTask("attempt-1", tagged)
    got = decode_task(json.loads(json.dumps(encode_task(claimed))))
    assert got == claimed and got.task.prompt == tagged.prompt
    assert tagged.prompt not in repr(got)


def test_the_workers_id_and_time_are_replaced():
    data = wire(real())
    data["benchmark_id"] = "from-the-worker"  # unknown field: rejected, not used
    with pytest.raises(InvalidWorkerMessageError):
        decode(data)
    clean = wire(real())
    record = decode(clean)
    assert record.benchmark_id == "api-id" and record.created_at == WHEN


def mutate(path, value):
    def apply(data):
        node = data
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return apply


def drop(key):
    return lambda data: data.pop(key)


MUTATIONS = {
    "extra field": lambda d: d.update(extra=MARKER),
    "missing field": drop("status"),
    "wrong type": mutate(["prompt_tokens"], MARKER),
    "bool as int": mutate(["warmup_runs"], True),
    "nan": mutate(["observations", 0, "total_ms"], float("nan")),
    "inf": mutate(["observations", 0, "ttft_ms"], float("inf")),
    "negative": mutate(["observations", 0, "total_ms"], -1.0),
    "too many observations": lambda d: d["observations"].extend(copy.deepcopy(d["observations"])),
    "bad index": mutate(["observations", 1, "index"], 7),
    "completed with a missing observation": lambda d: d["observations"].pop(),
    "offsets decreasing": mutate(["observations", 0, "token_offsets_ns"], [5, 3]),
    "offsets too long": mutate(["observations", 0, "token_offsets_ns"], list(range(300))),
    "offset not int": mutate(["observations", 0, "token_offsets_ns"], [MARKER]),
    "output tokens too big": mutate(["observations", 0, "output_tokens"], 10_000),
    "other model": mutate(["model_id"], f"other/{MARKER}"),
    "other revision": mutate(["revision"], "b" * 40),
    "other prompt hash": mutate(["prompt_sha256"], hashlib.sha256(MARKER.encode()).hexdigest()),
    "other prompt length": mutate(["prompt_chars"], 99),
    "other warmups": mutate(["warmup_runs"], 2),
    "other measured": mutate(["measured_runs"], 4),
    "other label": mutate(["label"], MARKER),
    "other config": mutate(["config", "max_new_tokens"], 99),
    "other protocol": mutate(["protocol_version"], MARKER),
    "bad status": mutate(["status"], MARKER),
    "error code with spaces": mutate(["error_code"], f"bad {MARKER}"),
    "huge environment": lambda d: d.update(environment={f"k{i}": "v" for i in range(100)}),
    "long environment value": mutate(["environment", "python"], MARKER * 100),
    "limitations not a list": mutate(["limitations"], MARKER),
    "bad resources": lambda d: d.update(resources={"samples": MARKER}),
    "not a dict": None,
}


@pytest.mark.parametrize("name", list(MUTATIONS))
def test_fabricated_or_malformed_records_are_rejected_without_quoting_them(name):
    data = wire(replace(real(), resources=RESOURCES))
    data["environment"].setdefault("python", "3.12")
    if MUTATIONS[name] is None:
        data = MARKER
    else:
        MUTATIONS[name](data)
    with pytest.raises(InvalidWorkerMessageError) as caught:
        decode(data)
    assert MARKER not in str(caught.value) + repr(caught.value)
    assert caught.value.code == "invalid_worker_message"
