import threading


class ExclusiveJobSlot:
    """One slot shared by every kind of background job (benchmark jobs, experiment runs), so
    only one of them runs at a time. ``release`` is idempotent."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held = False

    def try_acquire(self) -> bool:
        with self._lock:
            if self._held:
                return False
            self._held = True
            return True

    def release(self) -> None:
        with self._lock:
            self._held = False

    @property
    def held(self) -> bool:
        with self._lock:
            return self._held
