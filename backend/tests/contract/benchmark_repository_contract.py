"""Behavior every BenchmarkRepository implementation must satisfy."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.benchmarks.benchmark import LIMITATIONS, BenchmarkObservation, BenchmarkRecord
from app.domain.benchmarks.resources import ResourceSummary
from app.domain.exceptions import DuplicateRunError

RESOURCES = ResourceSummary(
    interval_ms=200,
    samples=7,
    process_cpu_percent_mean=105.5,
    process_cpu_percent_max=190.25,
    process_rss_mb_start=900.5,
    process_rss_mb_max=1010.0,
    process_rss_mb_end=1005.75,
    system_cpu_percent_mean=None,
    system_ram_total_mb=16384.0,
    system_ram_available_mb_min=4096.5,
    cpu_count=8,
    gpu="not captured",
    error="RuntimeError",
)

T0 = datetime(2026, 11, 29, 12, 0, 0, 123456, tzinfo=UTC)


def make_benchmark(benchmark_id="b1", offset_s=0, **overrides):
    fields = {
        "benchmark_id": benchmark_id,
        "created_at": T0 + timedelta(seconds=offset_s),
        "label": "smoke-1",
        "status": "completed",
        "error_code": None,
        "model_id": "HuggingFaceTB/SmolLM2-360M-Instruct",
        "revision": "a10cc1512eabd3dde888204e902eca88bddb4951",
        "prompt_tokens": 5,
        "config": {"max_new_tokens": 3, "temperature": 0.0, "top_k": None, "seed": None},
        "warmup_runs": 1,
        "measured_runs": 2,
        "observations": (
            BenchmarkObservation(0, 3, 10.5, 2.0, 500.0, 40.0, (100, 200, 300)),
            BenchmarkObservation(1, 1, 11.0, None, None, 12.0, (100,)),
        ),
        "environment": {"python": "3.12.16", "device": "cpu"},
        "limitations": LIMITATIONS,
    }
    fields.update(overrides)
    return BenchmarkRecord(**fields)


class BenchmarkRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    @pytest.fixture
    def repo(self, tmp_path):
        return self.make_repo(tmp_path)

    def test_roundtrip_preserves_observations_offsets_and_none(self, repo):
        record = make_benchmark()
        repo.add(record)
        assert repo.get("b1") == record

    def test_roundtrip_failed_record_with_no_label_and_no_observations(self, repo):
        record = make_benchmark(
            "bf", label=None, status="failed", error_code="inference_failed", observations=()
        )
        repo.add(record)
        assert repo.get("bf") == record

    def test_roundtrip_resources_full_and_none(self, repo):
        with_resources = make_benchmark("br", resources=RESOURCES)
        without = make_benchmark("bn", offset_s=1)
        repo.add(with_resources)
        repo.add(without)
        assert repo.get("br") == with_resources and repo.get("br").resources == RESOURCES
        assert repo.get("bn").resources is None

    def test_roundtrip_protocol_fields_including_none(self, repo):
        full = make_benchmark(
            "bp", protocol_version="inferx-bench-1", prompt_sha256="c" * 64, prompt_chars=42
        )
        legacy = make_benchmark("bl")
        repo.add(full)
        repo.add(legacy)
        assert repo.get("bp") == full
        got = repo.get("bl")
        assert (got.protocol_version, got.prompt_sha256, got.prompt_chars) == (None, None, None)

    def test_created_at_is_timezone_aware_utc(self, repo):
        repo.add(make_benchmark())
        assert repo.get("b1").created_at.utcoffset() == timedelta(0)

    def test_duplicate_add_raises(self, repo):
        repo.add(make_benchmark())
        with pytest.raises(DuplicateRunError):
            repo.add(make_benchmark())

    def test_get_unknown_is_none(self, repo):
        assert repo.get("nope") is None

    def test_list_newest_first_with_paging_and_tie_break(self, repo):
        for i in range(4):
            repo.add(make_benchmark(f"r{i}", offset_s=i))
        for bid in ("z", "y"):
            repo.add(make_benchmark(bid, offset_s=10))
        ids = [r.benchmark_id for r in repo.list(10, 0)]
        assert ids == ["y", "z", "r3", "r2", "r1", "r0"]
        assert [r.benchmark_id for r in repo.list(2, 2)] == ["r3", "r2"]

    def test_count_and_delete(self, repo):
        repo.add(make_benchmark())
        assert repo.count() == 1
        assert repo.delete("b1") is True and repo.delete("b1") is False
        assert repo.count() == 0 and repo.get("b1") is None

    def test_roundtrip_experiment_tags_full_and_none(self, repo):
        tagged = make_benchmark(
            "bt",
            experiment_id="e1",
            experiment_run_id="r1",
            point_index=2,
            point_label="context=256 tokens",
            kv_cache_estimate_bytes=123456,
        )
        plain = make_benchmark("bp2", offset_s=1)
        repo.add(tagged)
        repo.add(plain)
        assert repo.get("bt") == tagged
        got = repo.get("bp2")
        assert (got.experiment_id, got.experiment_run_id, got.point_index) == (None, None, None)
        assert (got.point_label, got.kv_cache_estimate_bytes) == (None, None)

    def test_list_for_run_is_ordered_by_point_index(self, repo):
        for index in (2, 0, 1):
            repo.add(
                make_benchmark(
                    f"p{index}",
                    offset_s=index,
                    experiment_id="e1",
                    experiment_run_id="r1",
                    point_index=index,
                    point_label=f"point {index}",
                )  # fmt: skip
            )
        repo.add(make_benchmark("other", experiment_id="e1", experiment_run_id="r2", point_index=0))
        repo.add(make_benchmark("plain", offset_s=3))
        assert [r.benchmark_id for r in repo.list_for_run("r1")] == ["p0", "p1", "p2"]
        assert repo.list_for_run("nope") == []

    def test_delete_for_experiment_removes_only_its_records(self, repo):
        repo.add(make_benchmark("a", experiment_id="e1", experiment_run_id="r1", point_index=0))
        repo.add(make_benchmark("b", experiment_id="e1", experiment_run_id="r2", point_index=0))
        repo.add(make_benchmark("c", experiment_id="e2", experiment_run_id="r3", point_index=0))
        repo.add(make_benchmark("plain"))
        assert repo.delete_for_experiment("e1") == 2
        assert repo.get("a") is None and repo.get("b") is None
        assert repo.get("c") is not None and repo.get("plain") is not None
        assert repo.delete_for_experiment("e1") == 0
