import pytest

from app.application.use_cases.estimate_cost import EstimateCost
from app.domain.benchmarks.cost import ASSUMPTIONS
from app.domain.exceptions import (
    BenchmarkNotCompletedError,
    BenchmarkNotFoundError,
    InvalidBenchmarkConfigError,
)
from tests.application.regression_fixtures import observation, record
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


def make(*records):
    repo = InMemoryBenchmarkRepository()
    for r in records:
        repo.add(r)
    return EstimateCost(repo)


def test_cost_is_the_domain_estimate_with_assumptions_and_the_environment():
    obs = tuple(observation(i, 2000.0, 100.0) for i in range(5))
    result = make(record("b1", observations=obs)).execute("b1", 3.6, "USD")
    assert result.estimate is True
    assert result.cost.cost_per_million_output_tokens == pytest.approx(10.0)
    assert result.cost.cost_per_request == pytest.approx(0.002)
    assert result.assumptions == ASSUMPTIONS
    assert result.environment == {"engine": "fake", "device": "cpu"}
    assert result.benchmark_id == "b1"


def test_unknown_and_not_completed_records():
    cost = make(record("failed", status="failed"), record("cancelled", status="cancelled"))
    with pytest.raises(BenchmarkNotFoundError):
        cost.execute("nope", 1.0, "USD")
    for target in ("failed", "cancelled"):
        with pytest.raises(BenchmarkNotCompletedError):
            cost.execute(target, 1.0, "USD")


@pytest.mark.parametrize(("price", "currency"), [(0, "USD"), (-1, "USD"), (1.0, "usd")])
def test_a_bad_price_or_currency_is_an_invalid_request(price, currency):
    with pytest.raises(InvalidBenchmarkConfigError):
        make(record("b1")).execute("b1", price, currency)
