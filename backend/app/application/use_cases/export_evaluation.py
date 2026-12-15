"""Export one evaluation as JSON (manifest, summary, items) or Markdown (readable report).

Neither format can contain dataset or generated text: the record does not hold any. Per-item
rows carry the index, score or failure code, token counts, latency and the output hash.
"""

import dataclasses
import json
from dataclasses import dataclass
from typing import Literal

from app.application.ports.outbound.evaluation_repository import EvaluationRepository
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from app.domain.evaluation.record import EvaluationRecord
from app.domain.exceptions import EvaluationNotFoundError

REPRODUCE_NOTE = (
    "To reproduce, supply the same dataset file (its SHA-256 is recorded here; INFERX does not "
    "keep the dataset) and the same configuration. Output can differ across hardware even with "
    "a seed."
)


@dataclass(frozen=True)
class ExportedEvaluation:
    filename: str
    content_type: str
    content: str


def _iso(record: EvaluationRecord) -> str:
    return record.created_at.isoformat().replace("+00:00", "Z")


def _manifest(r: EvaluationRecord) -> dict[str, object]:
    return {
        "evaluation_id": r.evaluation_id,
        "created_at": _iso(r),
        "label": r.label,
        "status": r.status,
        "protocol_version": r.protocol_version,
        "model_id": r.model_id,
        "revision": r.revision,
        "evaluator": {"name": r.evaluator_name, "version": r.evaluator_version},
        "dataset": dataclasses.asdict(r.dataset),
        "config": dict(r.config),
        "environment": dict(r.environment),
        "limitations": list(r.limitations),
        "reproduce": REPRODUCE_NOTE,
    }


def _summary(r: EvaluationRecord) -> dict[str, object]:
    s = r.summary
    return {
        "n_items": s.n_items,
        "n_scored": s.n_scored,
        "n_failed": s.n_failed,
        "n_not_run": s.n_not_run,
        "score_mean": s.score_mean,
        "pass_rate": s.pass_rate,
        "ttft_ms": {k: dataclasses.asdict(v) for k, v in s.ttft_ms.items()},
        "total_ms": {k: dataclasses.asdict(v) for k, v in s.total_ms.items()},
        "percentile_method": PERCENTILE_METHOD,
        "complete": s.complete,
    }


def _number(value: float | int | None, digits: int = 3) -> str:
    return (
        "—" if value is None else f"{value:.{digits}f}" if isinstance(value, float) else str(value)
    )


def _markdown(r: EvaluationRecord) -> str:
    s = r.summary
    lines = [
        f"# Evaluation {r.evaluation_id}",
        "",
        f"- protocol: {r.protocol_version}",
        f"- status: {r.status}" + ("" if s.complete else " (incomplete: not comparable)"),
        f"- model: {r.model_id} @ {r.revision}",
        f"- evaluator: {r.evaluator_name} v{r.evaluator_version}",
        f"- dataset: {r.dataset.name} ({r.dataset.item_count} items)",
        f"- dataset source: {r.dataset.source}",
        f"- dataset licence (as stated by the supplier): {r.dataset.licence}",
        f"- dataset SHA-256: {r.dataset.sha256}",
        f"- generation config: {json.dumps(dict(r.config), sort_keys=True)}",
        f"- environment: {json.dumps(dict(r.environment), sort_keys=True)}",
        "",
        "## Results",
        "",
        f"- scored: {s.n_scored} of {s.n_items}",
        f"- failed: {s.n_failed}",
        f"- not run: {s.n_not_run}",
        f"- mean score (scored items only): {_number(s.score_mean)}",
        f"- pass rate (score 1.0, scored items only): {_number(s.pass_rate)}",
        f"- TTFT mean ms: {_number(s.ttft_ms_mean)}; total mean ms: {_number(s.total_ms_mean)}",
        "",
        "## Limitations",
        "",
        *[f"- {text}" for text in r.limitations],
        "",
        f"## Reproducing\n\n{REPRODUCE_NOTE}",
        "",
        "## Items",
        "",
        "| index | status | score | failure | prompt tokens | output tokens | ttft ms | total ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i in r.items:
        lines.append(
            f"| {i.index} | {i.status} | {_number(i.score)} | {i.failure_code or ''} | "
            f"{_number(i.prompt_tokens)} | {_number(i.output_tokens)} | "
            f"{_number(i.ttft_ms)} | {_number(i.total_ms)} |"
        )
    return "\n".join(lines) + "\n"


class ExportEvaluation:
    def __init__(self, repository: EvaluationRepository) -> None:
        self._repository = repository

    def execute(self, evaluation_id: str, fmt: Literal["json", "md"]) -> ExportedEvaluation:
        record = self._repository.get(evaluation_id)
        if record is None:
            raise EvaluationNotFoundError("evaluation not found")
        if fmt == "json":
            doc = {
                "manifest": _manifest(record),
                "summary": _summary(record),
                "items": [dataclasses.asdict(i) for i in record.items],
            }
            return ExportedEvaluation(
                f"evaluation-{evaluation_id}.json", "application/json", json.dumps(doc, indent=2)
            )
        return ExportedEvaluation(
            f"evaluation-{evaluation_id}.md", "text/markdown", _markdown(record)
        )
