import pytest

from app.application.services.rate_limiter import TokenBucketLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _drain(limiter: TokenBucketLimiter, key_id: str, calls: int) -> None:
    for _ in range(calls):
        assert limiter.acquire(key_id) == 0.0


def test_a_minute_of_allowance_then_a_wait_then_a_refill():
    clock = Clock()
    limiter = TokenBucketLimiter(60, clock)
    _drain(limiter, "a", 60)
    assert limiter.acquire("a") == pytest.approx(1.0)
    clock.now += 1.0
    assert limiter.acquire("a") == 0.0


def test_one_keys_use_does_not_affect_another():
    limiter = TokenBucketLimiter(2, Clock())
    _drain(limiter, "a", 2)
    assert limiter.acquire("a") > 0
    assert limiter.acquire("b") == 0.0


def test_the_bucket_holds_at_most_one_minute():
    clock = Clock()
    limiter = TokenBucketLimiter(60, clock)
    _drain(limiter, "a", 1)
    clock.now += 3600
    _drain(limiter, "a", 60)
    assert limiter.acquire("a") > 0


def test_zero_switches_the_limit_off():
    limiter = TokenBucketLimiter(0, Clock())
    _drain(limiter, "a", 1000)


def test_a_refused_call_consumes_nothing():
    clock = Clock()
    limiter = TokenBucketLimiter(60, clock)
    _drain(limiter, "a", 60)
    for _ in range(50):
        limiter.acquire("a")
    clock.now += 1.0
    assert limiter.acquire("a") == 0.0
