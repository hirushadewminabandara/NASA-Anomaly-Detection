"""Token-bucket rate limiter (parent section 3.2 local safety budgets).

One instance per catalog. Sync-friendly: ``acquire()`` blocks via an
injected ``sleep`` so tests never really sleep (FakeClock pattern - the
injected clock + sleep recorder make throttle behavior fully
deterministic). Gaia DR4 / SIMBAD default to 1 query/s per parent 3.2.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator


class ConcurrencyGuard:
    """Limits concurrent in-flight queries (parent 3.2 single-automated-query
    mandates: NED "one automated query at a time", MPC single-object path).

    Semaphore-based: ``limit=1`` serializes in-flight queries. Complements
    the token bucket (which limits rate, not concurrency). The in-flight
    counter is observable for tests/reports.
    """

    def __init__(self, limit: int = 1) -> None:
        if limit < 1:
            raise ValueError(f"concurrency limit must be >= 1, got {limit}")
        self._semaphore = threading.Semaphore(limit)
        self._limit = limit
        self.in_flight = 0

    @property
    def limit(self) -> int:
        return self._limit

    @contextmanager
    def slot(self) -> Iterator[None]:
        """Hold one in-flight slot for the duration of the block."""
        self._semaphore.acquire()
        self.in_flight += 1
        try:
            yield
        finally:
            self.in_flight -= 1
            self._semaphore.release()


class TokenBucket:
    """Classic token bucket: ``capacity`` tokens, refills at ``rate_per_s``.

    capacity=1 + rate=1.0 -> at most 1 query/second (parent 3.2 budgets).
    Starts full, so the first acquire is immediate.
    """

    def __init__(
        self,
        rate_per_s: float,
        *,
        capacity: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate_per_s <= 0.0:
            raise ValueError(f"rate_per_s must be positive, got {rate_per_s}")
        if capacity <= 0.0:
            raise ValueError(f"capacity must be positive, got {capacity}")
        self._rate = rate_per_s
        self._capacity = capacity
        self._tokens = capacity
        self._clock = clock
        self._sleep = sleep
        self._last = clock()
        #: Total seconds spent waiting (observable for tests/reports).
        self.waited_seconds = 0.0

    def _refill(self) -> None:
        now = self._clock()
        elapsed = now - self._last
        if elapsed > 0.0:
            self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
            self._last = now

    def acquire(self, *, max_wait_s: float | None = None) -> bool:
        """Block until a token is available.

        Returns True when acquired; False when ``max_wait_s`` would elapse
        first (the caller then reports QUERY_FAILED / SCREENING_UNAVAILABLE
        instead of hammering the provider). Sleep requests go through the
        injected ``sleep`` (tests record them instead of sleeping).
        """
        waited = 0.0
        while True:
            self._refill()
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                self.waited_seconds += waited
                return True
            need = (1.0 - self._tokens) / self._rate
            if max_wait_s is not None and waited + need > max_wait_s:
                return False
            self._sleep(need)
            waited += need
