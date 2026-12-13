"""Export one benchmark as CSV (observations only) or a JSON document (full record).

CSV cells are numbers or the server-generated benchmark ID; the user-supplied label and all
text fields are JSON-only, so a spreadsheet never receives user-controlled text.
"""

import csv
import dataclasses
import io

from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from app.domain.exceptions import BenchmarkNotFoundError

CSV_COLUMNS = (
    "benchmark_id",
    "index",
    "output_tokens",
    "ttft_ms",
    "tpot_ms",
    "decode_tps",
    "total_ms",
)


class ExportBenchmark:
    def __init__(self, repository: BenchmarkRepository) -> None:
        self._repository = repository

    def csv(self, benchmark_id: str) -> str:
        record = self._get(benchmark_id)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(CSV_COLUMNS)
        for o in record.observations:
            row = (
                record.benchmark_id, o.index, o.output_tokens,
                o.ttft_ms, o.tpot_ms, o.decode_tps, o.total_ms,
            )  # fmt: skip
            writer.writerow("" if v is None else v for v in row)
        return out.getvalue()

    def json_document(self, benchmark_id: str) -> dict[str, object]:
        record = self._get(benchmark_id)
        doc = dataclasses.asdict(record)
        doc["created_at"] = record.created_at.isoformat().replace("+00:00", "Z")
        doc["limitations"] = list(record.limitations)
        doc["observations"] = [
            {**dataclasses.asdict(o), "token_offsets_ns": list(o.token_offsets_ns)}
            for o in record.observations
        ]
        doc["summaries"] = {k: dataclasses.asdict(v) for k, v in record.summaries.items()}
        doc["percentile_method"] = PERCENTILE_METHOD
        return doc

    def _get(self, benchmark_id: str) -> BenchmarkRecord:
        record = self._repository.get(benchmark_id)
        if record is None:
            raise BenchmarkNotFoundError("benchmark not found")
        return record
