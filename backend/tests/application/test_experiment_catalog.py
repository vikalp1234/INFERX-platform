import logging
from datetime import UTC, datetime

import pytest

from app.application.dto.limits import InputLimits
from app.application.use_cases.experiment_catalog import ExperimentCatalog, verify_prompt
from app.domain.exceptions import (
    ExperimentNotFoundError,
    ExperimentRunningError,
    InvalidExperimentError,
    InvalidPromptError,
    PromptHashMismatchError,
)
from app.domain.experiments.experiment import prompt_identity
from app.domain.inference.generation import GenerationConfig
from tests.contract.benchmark_repository_contract import make_benchmark
from tests.contract.experiment_repository_contract import make_run
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository

MARKER = "SECRET-PROMPT-MARKER"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class Spy(InMemoryExperimentRepository):
    def __init__(self):
        super().__init__()
        self.args: list[object] = []

    def add(self, experiment):
        self.args.append(experiment)
        super().add(experiment)


def make(active=False):
    experiments, benchmarks = Spy(), InMemoryBenchmarkRepository()
    state = {"active": active}
    catalog = ExperimentCatalog(
        experiments,
        benchmarks,
        runs_active=lambda _id: state["active"],
        limits=InputLimits(200, 64),
        clock=lambda: NOW,
        id_factory=iter(f"exp{i}" for i in range(100)).__next__,
    )
    return catalog, experiments, benchmarks, state


def create_repeat(catalog, prompt=f"{MARKER} hello", **over):
    args = {
        "name": "repeat-1", "question": "Is it stable?", "kind": "repeat", "warmup_runs": 1,
        "measured_runs": 5, "config": GenerationConfig(max_new_tokens=8), "prompt": prompt,
        "sweep_targets": None,
    }  # fmt: skip
    args.update(over)
    return catalog.create(**args)


def create_sweep(catalog, **over):
    args = {
        "name": "sweep-1", "question": "Context cost?", "kind": "context_sweep", "warmup_runs": 1,
        "measured_runs": 5, "config": None, "prompt": None,
        "sweep_targets": [64, 16],
    }  # fmt: skip
    args.update(over)
    return catalog.create(**args)


def test_create_repeat_stores_hash_and_length_but_never_the_prompt():
    catalog, experiments, *_ = make()
    e = create_repeat(catalog)
    sha, chars = prompt_identity(f"{MARKER} hello")
    assert (e.prompt_sha256, e.prompt_chars, e.kind) == (sha, chars, "repeat")
    assert e.sweep_targets is None and e.created_at == NOW and e.experiment_id == "exp0"
    assert MARKER not in repr(experiments.args) and MARKER not in repr(experiments.get("exp0"))
    assert MARKER not in repr(catalog.list(10, 0))


def test_create_sweep_sorts_targets_stores_recipe_and_defaults_to_16_tokens():
    catalog, *_ = make()
    e = create_sweep(catalog)
    assert e.sweep_targets == (16, 64) and e.prompt_sha256 is None
    assert e.sweep_filler and e.sweep_filler_version == "sweep-filler-1"
    assert e.config["max_new_tokens"] == 16 and e.config["temperature"] == 0.0


def test_explicit_sweep_max_new_tokens_is_kept():
    catalog, *_ = make()
    assert (
        create_sweep(catalog, config=GenerationConfig(max_new_tokens=32)).config["max_new_tokens"]
        == 32
    )


def test_invalid_definitions_and_prompts_are_rejected_and_nothing_is_stored():
    catalog, experiments, *_ = make()
    with pytest.raises(InvalidExperimentError):
        create_repeat(catalog, name="=bad")
    with pytest.raises(InvalidExperimentError):
        create_sweep(catalog, sweep_targets=[17])
    with pytest.raises(InvalidPromptError):
        create_repeat(catalog, prompt="   ")
    with pytest.raises(InvalidPromptError):
        create_repeat(catalog, prompt="x" * 201)
    assert experiments.count() == 0


def test_list_get_count_and_404():
    catalog, *_ = make()
    create_repeat(catalog)
    create_sweep(catalog)
    items, total = catalog.list(1, 0)
    assert total == 2 and len(items) == 1
    assert catalog.get("exp0").name == "repeat-1"
    with pytest.raises(ExperimentNotFoundError):
        catalog.get("nope")


def test_delete_removes_experiment_runs_and_only_its_records():
    catalog, experiments, benchmarks, _ = make()
    create_repeat(catalog)
    experiments.add_run(make_run("r1", "exp0"))
    benchmarks.add(
        make_benchmark("point", experiment_id="exp0", experiment_run_id="r1", point_index=0)
    )
    benchmarks.add(make_benchmark("ordinary"))
    catalog.delete("exp0")
    assert experiments.get("exp0") is None and experiments.get_run("r1") is None
    assert benchmarks.get("point") is None and benchmarks.get("ordinary") is not None


def test_delete_is_refused_while_a_run_is_active_and_unknown_is_404():
    catalog, experiments, benchmarks, state = make(active=True)
    create_repeat(catalog)
    benchmarks.add(
        make_benchmark("point", experiment_id="exp0", experiment_run_id="r1", point_index=0)
    )
    with pytest.raises(ExperimentRunningError):
        catalog.delete("exp0")
    assert experiments.get("exp0") is not None and benchmarks.get("point") is not None
    state["active"] = False
    with pytest.raises(ExperimentNotFoundError):
        catalog.delete("nope")


def test_verify_prompt_accepts_the_same_text_and_rejects_anything_else(caplog):
    catalog, *_ = make()
    e = create_repeat(catalog, prompt="Hello World")
    verify_prompt(e, "Hello World")
    for wrong in ("hello world", "Hello World ", "Hello  World", f"{MARKER} other"):
        with caplog.at_level(logging.DEBUG), pytest.raises(PromptHashMismatchError) as info:
            verify_prompt(e, wrong)
        assert wrong not in str(info.value) and "Hello World" not in str(info.value)
    assert MARKER not in caplog.text
