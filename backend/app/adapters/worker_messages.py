"""JSON messages between the API and a standalone benchmark worker.

The task goes out in the response to a claim; the record comes back in a result request. The
record is validated hard: it comes from another process and must match the task it answers.
Errors are fixed strings that name a field of ours and never quote the message.
"""

import hashlib
import math
import re
from dataclasses import fields
from datetime import datetime
from typing import Any

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.experiment_tag import ExperimentTag
from app.application.services.worker_broker import ClaimedTask
from app.domain.benchmarks.benchmark import (
    PROTOCOL_VERSION,
    BenchmarkObservation,
    BenchmarkRecord,
)
from app.domain.benchmarks.resources import ResourceSummary
from app.domain.exceptions import InferxError, InvalidWorkerMessageError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec

_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_STATUSES = ("completed", "failed", "cancelled")
_RECORD_KEYS = frozenset(
    "status error_code model_id revision prompt_tokens config warmup_runs measured_runs label "
    "observations environment limitations protocol_version prompt_sha256 prompt_chars "
    "resources".split()
)
_OBSERVATION_KEYS = frozenset(
    "index output_tokens ttft_ms tpot_ms decode_tps total_ms token_offsets_ns".split()
)
_RESOURCE_KEYS = frozenset(f.name for f in fields(ResourceSummary))
_MAX_ENV_ENTRIES, _MAX_ENV_TEXT, _MAX_LIMITATIONS, _MAX_LIMITATION_TEXT = 64, 200, 20, 500


def _bad(field: str) -> InvalidWorkerMessageError:
    return InvalidWorkerMessageError(f"invalid worker message: {field}")


def _int(value: object, field: str, low: int = 0, high: int = 10**9) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _bad(field)
    return value


def _num(value: object, field: str, nullable: bool = False) -> float | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _bad(field)
    if not math.isfinite(value) or value < 0:
        raise _bad(field)
    return float(value)


def _text(value: object, field: str, limit: int, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise _bad(field)
    return value


def _dict(value: object, field: str, keys: frozenset[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise _bad(field)
    return value


# ---- task ---------------------------------------------------------------------------------


def encode_task(claimed: ClaimedTask) -> dict[str, Any]:
    task = claimed.task
    tag = task.tag
    return {
        "attempt_id": claimed.attempt_id,
        "prompt": task.prompt,
        "config": task.config.as_dict(),
        "warmup_runs": task.warmup_runs,
        "measured_runs": task.measured_runs,
        "label": task.label,
        "request_id": task.request_id,
        "tag": None
        if tag is None
        else {
            "experiment_id": tag.experiment_id,
            "run_id": tag.run_id,
            "point_index": tag.point_index,
            "point_label": tag.point_label,
            "kv_cache_estimate_bytes": tag.kv_cache_estimate_bytes,
        },
    }


def decode_task(data: dict[str, Any]) -> ClaimedTask:
    """Worker side: rebuild the task from the claim response."""
    tag = data.get("tag")
    try:
        task = BenchmarkTask(
            prompt=data["prompt"],
            config=GenerationConfig(**data["config"]),
            warmup_runs=data["warmup_runs"],
            measured_runs=data["measured_runs"],
            label=data["label"],
            tag=None if tag is None else ExperimentTag(**tag),
            request_id=data.get("request_id"),
        )
        return ClaimedTask(str(data["attempt_id"]), task)
    except (KeyError, TypeError, ValueError, InferxError) as exc:
        raise _bad("task") from exc


# ---- record -------------------------------------------------------------------------------


def encode_record(record: BenchmarkRecord) -> dict[str, Any]:
    resources = record.resources
    return {
        "status": record.status,
        "error_code": record.error_code,
        "model_id": record.model_id,
        "revision": record.revision,
        "prompt_tokens": record.prompt_tokens,
        "config": dict(record.config),
        "warmup_runs": record.warmup_runs,
        "measured_runs": record.measured_runs,
        "label": record.label,
        "observations": [
            {
                "index": o.index,
                "output_tokens": o.output_tokens,
                "ttft_ms": o.ttft_ms,
                "tpot_ms": o.tpot_ms,
                "decode_tps": o.decode_tps,
                "total_ms": o.total_ms,
                "token_offsets_ns": list(o.token_offsets_ns),
            }
            for o in record.observations
        ],
        "environment": dict(record.environment),
        "limitations": list(record.limitations),
        "protocol_version": record.protocol_version,
        "prompt_sha256": record.prompt_sha256,
        "prompt_chars": record.prompt_chars,
        "resources": None
        if resources is None
        else {f.name: getattr(resources, f.name) for f in fields(ResourceSummary)},
    }


def decode_record(
    data: object,
    task: BenchmarkTask,
    spec: ModelSpec,
    max_output_tokens: int,
    benchmark_id: str,
    created_at: datetime,
) -> BenchmarkRecord:
    """API side: validate a worker's record against the task it answers and build the record.

    ``benchmark_id`` and ``created_at`` are the API's own; the worker's clock is not trusted.
    """
    d = _dict(data, "record", _RECORD_KEYS)
    status = d["status"]
    if status not in _STATUSES:
        raise _bad("status")
    error_code = _text(d["error_code"], "error_code", 64, nullable=True)
    if error_code is not None and not _CODE.fullmatch(error_code):
        raise _bad("error_code")
    if d["model_id"] != spec.model_id:
        raise _bad("model_id")
    if d["revision"] != spec.revision:
        raise _bad("revision")
    if d["protocol_version"] != PROTOCOL_VERSION:
        raise _bad("protocol_version")
    if d["config"] != task.config.as_dict():
        raise _bad("config")
    if d["warmup_runs"] != task.warmup_runs or isinstance(d["warmup_runs"], bool):
        raise _bad("warmup_runs")
    if d["measured_runs"] != task.measured_runs or isinstance(d["measured_runs"], bool):
        raise _bad("measured_runs")
    if d["label"] != task.label:
        raise _bad("label")
    if d["prompt_sha256"] != hashlib.sha256(task.prompt.encode()).hexdigest():
        raise _bad("prompt_sha256")
    if d["prompt_chars"] != len(task.prompt) or isinstance(d["prompt_chars"], bool):
        raise _bad("prompt_chars")
    prompt_tokens = _int(d["prompt_tokens"], "prompt_tokens", 0, 1_000_000)

    raw = d["observations"]
    if not isinstance(raw, list) or len(raw) > task.measured_runs:
        raise _bad("observations")
    if status == "completed" and len(raw) != task.measured_runs:
        raise _bad("observations")  # only a failed or cancelled run may be partial
    observations = []
    for position, item in enumerate(raw):
        o = _dict(item, "observation", _OBSERVATION_KEYS)
        if _int(o["index"], "index") != position:
            raise _bad("index")
        offsets = o["token_offsets_ns"]
        if not isinstance(offsets, list) or len(offsets) > max_output_tokens:
            raise _bad("token_offsets_ns")
        checked = [_int(v, "token_offsets_ns", 0, 10**15) for v in offsets]
        if checked != sorted(checked):
            raise _bad("token_offsets_ns")
        total = _num(o["total_ms"], "total_ms")
        observations.append(
            BenchmarkObservation(
                index=position,
                output_tokens=_int(o["output_tokens"], "output_tokens", 0, max_output_tokens),
                ttft_ms=_num(o["ttft_ms"], "ttft_ms", nullable=True),
                tpot_ms=_num(o["tpot_ms"], "tpot_ms", nullable=True),
                decode_tps=_num(o["decode_tps"], "decode_tps", nullable=True),
                total_ms=total if total is not None else 0.0,
                token_offsets_ns=tuple(checked),
            )
        )

    environment = d["environment"]
    if not isinstance(environment, dict) or len(environment) > _MAX_ENV_ENTRIES:
        raise _bad("environment")
    for key, value in environment.items():
        _text(key, "environment", 64)
        _text(value, "environment", _MAX_ENV_TEXT)
    limitations = d["limitations"]
    if not isinstance(limitations, list) or len(limitations) > _MAX_LIMITATIONS:
        raise _bad("limitations")
    for text in limitations:
        _text(text, "limitations", _MAX_LIMITATION_TEXT)

    tag = task.tag
    return BenchmarkRecord(
        benchmark_id=benchmark_id,
        created_at=created_at,
        label=task.label,
        status=status,
        error_code=error_code,
        model_id=spec.model_id,
        revision=spec.revision,
        prompt_tokens=prompt_tokens,
        config=task.config.as_dict(),
        warmup_runs=task.warmup_runs,
        measured_runs=task.measured_runs,
        observations=tuple(observations),
        environment=dict(environment),
        limitations=tuple(limitations),
        protocol_version=PROTOCOL_VERSION,
        prompt_sha256=d["prompt_sha256"],
        prompt_chars=d["prompt_chars"],
        resources=_resources(d["resources"]),
        experiment_id=None if tag is None else tag.experiment_id,
        experiment_run_id=None if tag is None else tag.run_id,
        point_index=None if tag is None else tag.point_index,
        point_label=None if tag is None else tag.point_label,
        kv_cache_estimate_bytes=None if tag is None else tag.kv_cache_estimate_bytes,
    )


def _resources(value: object) -> ResourceSummary | None:
    if value is None:
        return None
    r = _dict(value, "resources", _RESOURCE_KEYS)
    if r["gpu"] != "not captured":
        raise _bad("resources")
    error = _text(r["error"], "resources", 200, nullable=True)
    return ResourceSummary(
        interval_ms=_int(r["interval_ms"], "resources", 0, 10**6),
        samples=_int(r["samples"], "resources", 0, 10**7),
        process_cpu_percent_mean=_num(r["process_cpu_percent_mean"], "resources", True),
        process_cpu_percent_max=_num(r["process_cpu_percent_max"], "resources", True),
        process_rss_mb_start=_num(r["process_rss_mb_start"], "resources") or 0.0,
        process_rss_mb_max=_num(r["process_rss_mb_max"], "resources") or 0.0,
        process_rss_mb_end=_num(r["process_rss_mb_end"], "resources") or 0.0,
        system_cpu_percent_mean=_num(r["system_cpu_percent_mean"], "resources", True),
        system_ram_total_mb=_num(r["system_ram_total_mb"], "resources") or 0.0,
        system_ram_available_mb_min=_num(r["system_ram_available_mb_min"], "resources") or 0.0,
        cpu_count=_int(r["cpu_count"], "resources", 0, 100_000),
        gpu="not captured",
        error=error,
    )
