import pytest

from app.application.dto.matrix import MatrixRecord, VariantResult
from app.application.use_cases.read_matrix import ReadMatrix
from app.domain.benchmarks.agreement import OutputAgreement
from app.domain.exceptions import MatrixNotFoundError
from tests.application.regression_fixtures import WHEN, record
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository


def matrix(variants):
    return MatrixRecord("m1", "completed", WHEN, WHEN, None, "a" * 64, 5, {}, tuple(variants))


def done(precision, benchmark_id):
    agreement = None if precision == "float32" else OutputAgreement(True, 3, 3, 3, 1.0)
    return VariantResult(precision, "completed", precision, benchmark_id, None, agreement, True)


def build(variants, records):
    benchmarks = InMemoryBenchmarkRepository()
    for r in records:
        benchmarks.add(r)
    matrices = InMemoryMatrixRepository()
    matrices.save(matrix(variants))
    return ReadMatrix(matrices, benchmarks)


def test_a_clearly_slower_variant_reads_as_a_regression_against_the_reference():
    reader = build(
        [done("float32", "ref"), done("bfloat16", "slow"), done("float16", "same")],
        [
            record("ref", 100.0, seed=1),
            record("slow", 200.0, seed=2),
            record("same", 100.0, seed=3),
        ],
    )
    report = reader.execute("m1")
    verdicts = {j.metric: j.verdict for j in report.speed["bfloat16"]}
    assert verdicts["total_ms"] == "regression"
    assert {j.verdict for j in report.speed["float16"]} <= {"no_detectable_change"}
    assert "float32" not in report.speed


def test_failed_variants_and_deleted_records_have_no_speed_entry():
    failed = VariantResult("bfloat16", "failed", None, None, "model_load_failed", None, None)
    reader = build([done("float32", "ref"), failed, done("float16", "gone")], [record("ref")])
    report = reader.execute("m1")
    assert report.speed == {}


def test_a_missing_reference_record_gives_no_speed_entries():
    reader = build([done("float32", "gone"), done("bfloat16", "x")], [record("x")])
    assert reader.execute("m1").speed == {}


def test_unknown_matrix_raises():
    reader = build([done("float32", "ref")], [record("ref")])
    with pytest.raises(MatrixNotFoundError):
        reader.execute("nope")


def test_the_report_carries_the_stored_record():
    reader = build([done("float32", "ref")], [record("ref")])
    assert reader.execute("m1").record.matrix_id == "m1"


def test_an_interrupted_matrix_shows_no_variant_as_still_running():
    from dataclasses import replace

    stuck = replace(matrix([done("float32", "ref")]), status="failed", error_code="interrupted")
    running = VariantResult("bfloat16", "running", None, None, None, None, None)
    pending = VariantResult("float16", "pending", None, None, None, None, None)
    stuck = replace(stuck, variants=(*stuck.variants, running, pending))
    repo = InMemoryMatrixRepository()
    repo.save(stuck)
    shown = ReadMatrix(repo, InMemoryBenchmarkRepository()).execute("m1").record
    assert [v.status for v in shown.variants] == ["completed", "failed", "skipped"]
    assert shown.variants[1].error_code == "interrupted"


def test_an_active_matrix_keeps_its_running_and_pending_variants():
    from dataclasses import replace

    live = replace(matrix([done("float32", "ref")]), status="running")
    live = replace(
        live,
        variants=(
            *live.variants,
            VariantResult("bfloat16", "running", None, None, None, None, None),
            VariantResult("float16", "pending", None, None, None, None, None),
        ),
    )
    repo = InMemoryMatrixRepository()
    repo.save(live)
    shown = ReadMatrix(repo, InMemoryBenchmarkRepository()).execute("m1").record
    assert [v.status for v in shown.variants] == ["completed", "running", "pending"]
