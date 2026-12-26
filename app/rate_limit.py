"""A small sliding-window rate limiter that lives in memory.

Good enough for one server. With several servers each would count separately,
so a real multi-server system would keep the counters in Redis instead.
"""
import logging
import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

from app.config import settings

logger = logging.getLogger("splitsmart.security")


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock  # injectable so tests can fake the passing of time
        self._hits: dict[str, deque[float]] = {}
        self._longest_window = 1
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        """Count one request for `key`. Raise 429 if it already used up `limit` in the window."""
        if not settings.rate_limit_enabled:
            return

        now = self._clock()
        with self._lock:
            self._longest_window = max(self._longest_window, window_seconds)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()  # forget requests that fell out of the window

            if len(hits) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - hits[0])))
                # log only the kind of limit, never the key (it may contain an email)
                logger.warning("rate limit hit", extra={"fields": {"limit": key.split(":")[0]}})
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)
            if len(self._hits) > 5000:
                self._purge(now)

    def _purge(self, now: float) -> None:
        """Drop keys nobody has used recently, so memory cannot grow forever."""
        stale = [k for k, hits in self._hits.items() if not hits or now - hits[-1] > self._longest_window]
        for key in stale:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
