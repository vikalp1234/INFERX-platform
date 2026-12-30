"""Requests per minute per API key: a token bucket, in this process's memory only."""

import threading
import time
from collections.abc import Callable


class TokenBucketLimiter:
    """Each key holds up to one minute of allowance, refilled continuously; 0 = no limit."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._capacity = float(per_minute)
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}  # key id -> (tokens, last seen)

    def acquire(self, key_id: str) -> float:
        """Take one request: 0.0 if allowed, else the seconds until one is available."""
        if not self._capacity:
            return 0.0
        rate = self._capacity / 60.0
        with self._lock:
            now = self._clock()
            tokens, seen = self._buckets.get(key_id, (self._capacity, now))
            tokens = min(self._capacity, tokens + (now - seen) * rate)
            if tokens >= 1.0:
                self._buckets[key_id] = (tokens - 1.0, now)
                return 0.0
            self._buckets[key_id] = (tokens, now)
            return (1.0 - tokens) / rate
