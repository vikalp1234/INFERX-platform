"""Builders shared by the results and report tests (synthetic data only)."""

from datetime import timedelta

from app.domain.benchmarks.benchmark import PROTOCOL_VERSION, BenchmarkObservation
from app.domain.experiments.experiment import SWEEP_FILLER, SWEEP_FILLER_VERSION
from tests.contract.benchmark_repository_contract import RESOURCES, T0, make_benchmark
from tests.contract.experiment_repository_contract import make_repeat, make_run, make_sweep

__all__ = ["RESOURCES", "T0", "make_point", "make_repeat", "make_run", "make_sweep", "obs"]


def obs(count, ttft=10.0, output_tokens=16, step=0.5):
    return tuple(
        BenchmarkObservation(i, output_tokens, ttft + i * step, 2.0, 500.0, 40.0 + i, (100, 200))
        for i in range(count)
    )


def make_point(
    run_id="r1", experiment_id="s1", index=0, label="context=16 tokens", observations=None,
    prompt_tokens=16, kv=1024, **over,
):  # fmt: skip
    fields = {
        "benchmark_id": f"{run_id}-p{index}",
        "offset_s": index,
        "label": "sweep-1",
        "config": {"max_new_tokens": 16, "temperature": 0.0},
        "prompt_tokens": prompt_tokens,
        "observations": obs(25) if observations is None else observations,
        "protocol_version": PROTOCOL_VERSION,
        "experiment_id": experiment_id,
        "experiment_run_id": run_id,
        "point_index": index,
        "point_label": label,
        "kv_cache_estimate_bytes": kv,
        "resources": RESOURCES,
        "measured_runs": 25,
        "warmup_runs": 1,
    }
    fields.update(over)
    return make_benchmark(**fields)


def later(run, seconds):
    from dataclasses import replace

    return replace(run, created_at=run.created_at + timedelta(seconds=seconds))


__all__ += ["SWEEP_FILLER", "SWEEP_FILLER_VERSION", "later"]
