import threading
import time


class TokenBucket:
    """Per-user token bucket: capacity = per-minute limit, refills continuously."""

    def __init__(self, per_minute: int, clock=time.monotonic):
        self.cap = per_minute
        self.rate = per_minute / 60.0
        self.clock = clock
        self._b: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self._lock:
            now = self.clock()
            tokens, last = self._b.get(key, (float(self.cap), now))
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            ok = tokens >= 1
            self._b[key] = (tokens - 1 if ok else tokens, now)
            return ok
