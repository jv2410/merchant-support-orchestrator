"""In-memory token bucket per API key (single instance; a shared store would be needed for
several replicas)."""

import time
from collections.abc import Callable
from threading import Lock


class RateLimiter:
    def __init__(self, per_minute: int, now: Callable[[], float] = time.monotonic):
        self.capacity = per_minute
        self.rate = per_minute / 60.0  # tokens per second
        self.now = now
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = Lock()

    def blocked(self, key: str) -> tuple[bool, int]:
        """Whether `key` has no token left, without consuming one."""
        if self.capacity <= 0:
            return False, 0
        with self._lock:
            t = self.now()
            tokens, last = self._buckets.get(key, (float(self.capacity), t))
            tokens = min(self.capacity, tokens + (t - last) * self.rate)
            if tokens >= 1:
                return False, 0
            return True, max(1, int((1 - tokens) / self.rate) + 1)

    def check(self, key: str) -> tuple[bool, int]:
        """(allowed, retry_after_seconds). per_minute <= 0 disables the limit."""
        if self.capacity <= 0:
            return True, 0
        with self._lock:
            t = self.now()
            tokens, last = self._buckets.get(key, (float(self.capacity), t))
            tokens = min(self.capacity, tokens + (t - last) * self.rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, t)
                return True, 0
            self._buckets[key] = (tokens, t)
            return False, max(1, int((1 - tokens) / self.rate) + 1)
