import dataclasses
import json
import logging
from datetime import UTC, datetime

from app.application.services.run_recorder import RunRecorder
from app.domain.inference.generation import FinishReason, GenerationConfig, GenerationResult
from app.domain.inference.timings import GenerationTimings
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.in_memory_run_repository import InMemoryRunRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a10cc1512eabd3dde888204e902eca88bddb4951")
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
MS = 1_000_000
MARKER = "RESPONSE-MARKER-xyz"


def make_recorder(repo=None):
    repo = repo if repo is not None else InMemoryRunRepository()
    return RunRecorder(repo, FakeEnvironmentProbe(), SPEC, clock=lambda: NOW), repo


def make_result(finish=FinishReason.LENGTH):
    timings = GenerationTimings(
        1000, (1000 + 100 * MS, 1000 + 150 * MS, 1000 + 200 * MS), 1000 + 210 * MS
    )
    return GenerationResult(MARKER, 5, 3, timings, finish)


CONFIG = GenerationConfig(max_new_tokens=3, temperature=0.8, top_k=40, top_p=0.9, seed=7)


def test_success_record_has_exact_fields():
    recorder, repo = make_recorder()
    recorder.record_success("generate", "req-1", CONFIG, make_result())
    record = repo.get("req-1")
    assert record.status == "completed"
    assert record.kind == "generate"
    assert record.created_at == NOW
    assert (record.model_id, record.revision) == (SPEC.model_id, SPEC.revision)
    assert record.finish_reason == "length"
    assert (record.prompt_tokens, record.output_tokens) == (5, 3)
    assert record.config == {
        "max_new_tokens": 3,
        "temperature": 0.8,
        "top_k": 40,
        "top_p": 0.9,
        "repetition_penalty": 1.0,
        "seed": 7,
    }
    assert record.token_offsets_ns == (100 * MS, 150 * MS, 200 * MS)
    assert record.ttft_ms == 100.0
    assert record.tpot_ms == 50.0
    assert record.decode_tps == 20.0
    assert record.total_ms == 210.0
    assert record.environment == FakeEnvironmentProbe().snapshot()
    assert record.source == "live"


def test_failure_record_has_status_and_code_without_text():
    recorder, repo = make_recorder()
    recorder.record_failure("stream", "req-2", CONFIG, "inference_failed")
    record = repo.get("req-2")
    assert (record.status, record.error_code, record.kind) == (
        "failed",
        "inference_failed",
        "stream",
    )
    assert record.prompt_tokens is None and record.ttft_ms is None
    assert record.token_offsets_ns == ()


def test_cancelled_record_with_and_without_result():
    recorder, repo = make_recorder()
    recorder.record_cancelled("stream", "c1", CONFIG, make_result(FinishReason.CANCELLED))
    recorder.record_cancelled("stream", "c2", CONFIG, None)
    assert repo.get("c1").status == "cancelled"
    assert repo.get("c1").finish_reason == "cancelled"
    assert repo.get("c2").status == "cancelled"
    assert repo.get("c2").output_tokens is None


def test_no_record_field_contains_response_text():
    recorder, repo = make_recorder()
    recorder.record_success("generate", "req-3", CONFIG, make_result())
    payload = json.dumps(dataclasses.asdict(repo.get("req-3")), default=str)
    assert MARKER not in payload


def test_repository_failure_is_swallowed_and_logged_without_text(caplog):
    class Broken(InMemoryRunRepository):
        def add(self, record):
            raise RuntimeError(f"db down {MARKER}")

    recorder, _ = make_recorder(Broken())
    with caplog.at_level(logging.ERROR):
        recorder.record_success("generate", "req-4", CONFIG, make_result())
    assert any(r.message == "persist_failed" for r in caplog.records)
    assert MARKER not in caplog.text
    assert (
        next(r for r in caplog.records if r.message == "persist_failed").error_type
        == "RuntimeError"
    )
