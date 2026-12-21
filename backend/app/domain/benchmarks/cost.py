"""Cost estimate for a benchmark record, from a price the caller supplies.

An estimate, never a measurement: it assumes the machine is billed only for this workload and
is busy all the time with one request at a time. INFERX has no price list; the price and the
currency label come from the caller and are returned with the result.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.benchmarks.benchmark import BenchmarkObservation

MAX_HOURLY_PRICE = 1_000_000.0
_CURRENCY = re.compile(r"[A-Z]{3}")

ASSUMPTIONS: tuple[str, ...] = (
    "The machine is billed only for this workload.",
    "The machine is busy 100% of the time, one request at a time.",
    "The hourly price is the one you entered; INFERX has no price list.",
    "Model load time, idle time, storage and network are not included.",
    "Batching and concurrency are not included.",
    "Cost per million output tokens uses the mean decode rate, which leaves out the first token "
    "(time to first token, including prefill); cost per request uses the full request time, "
    "so it is the higher, more complete figure.",
    "The numbers describe only the hardware and software in this record's environment.",
)


@dataclass(frozen=True)
class CostEstimate:
    hourly_price: float
    currency: str
    n_observations: int
    mean_decode_tps: float | None
    mean_total_ms: float | None
    cost_per_million_output_tokens: float | None
    cost_per_request: float | None


def estimate_cost(
    observations: Sequence[BenchmarkObservation], hourly_price: float, currency: str
) -> CostEstimate:
    if not math.isfinite(hourly_price) or not 0 < hourly_price <= MAX_HOURLY_PRICE:
        raise ValueError("hourly price must be greater than 0 and at most 1,000,000")
    if not _CURRENCY.fullmatch(currency):
        raise ValueError("currency must be three capital letters")
    tps = [o.decode_tps for o in observations if o.decode_tps is not None]
    mean_tps = sum(tps) / len(tps) if tps else None
    mean_ms = sum(o.total_ms for o in observations) / len(observations) if observations else None
    per_million = (
        None if not mean_tps else hourly_price / (mean_tps * 3600) * 1_000_000
    )  # tokens per second to dollars per million tokens
    per_request = None if mean_ms is None else hourly_price * mean_ms / 3_600_000
    return CostEstimate(
        hourly_price, currency, len(observations), mean_tps, mean_ms, per_million, per_request
    )
