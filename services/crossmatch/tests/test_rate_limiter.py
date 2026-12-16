"""Token-bucket rate limiter tests (injected clock/sleep - no real waiting).

Parent section 3.2 local safety budgets: Gaia DR4 / SIMBAD default to
1 query/s (capacity 1 token).
"""

from __future__ import annotations

import threading

import pytest

from crossmatch.live.rate_limiter import ConcurrencyGuard, TokenBucket


class FakeClock:
    """Deterministic clock: sleep() records the request and advances time."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_first_acquire_is_immediate() -> None:
    clock = FakeClock()
    bucket = TokenBucket(1.0, clock=clock, sleep=clock.sleep)
    assert bucket.acquire() is True
    assert clock.sleeps == []
    assert bucket.waited_seconds == 0.0


def test_second_acquire_throttles_to_rate() -> None:
    clock = FakeClock()
    bucket = TokenBucket(1.0, clock=clock, sleep=clock.sleep)
    assert bucket.acquire() is True
    assert bucket.acquire() is True  # second query waits ~1s at 1 query/s
    assert len(clock.sleeps) == 1
    assert clock.sleeps[0] == pytest.approx(1.0)
    assert bucket.waited_seconds == pytest.approx(1.0)


def test_refill_over_time_capped_at_capacity() -> None:
    clock = FakeClock()
    bucket = TokenBucket(1.0, clock=clock, sleep=clock.sleep)
    assert bucket.acquire() is True
    clock.now += 2.0  # refill of 2 tokens, capped at capacity 1
    assert bucket.acquire() is True
    assert clock.sleeps == []  # token was available; no wait


def test_max_wait_gives_up_without_sleeping_past_budget() -> None:
    def fixed() -> float:
        return 0.0  # clock that never advances

    sleeps: list[float] = []
    bucket = TokenBucket(0.5, clock=fixed, sleep=sleeps.append)  # 2s per token
    assert bucket.acquire() is True  # bucket starts full
    # Next token needs 2 s; the budget is 1 s -> give up without sleeping.
    assert bucket.acquire(max_wait_s=1.0) is False
    assert sleeps == []


def test_invalid_rate_raises() -> None:
    with pytest.raises(ValueError):
        TokenBucket(0.0)
    with pytest.raises(ValueError):
        TokenBucket(1.0, capacity=0.0)


# ------------------------------------------------------- ConcurrencyGuard
# Parent 3.2 single-automated-query mandates (NED "one automated query at a
# time", MPC single-object path): the guard serializes in-flight queries.


def test_concurrency_guard_serializes_in_flight() -> None:
    guard = ConcurrencyGuard(1)
    hold = threading.Event()
    release = threading.Event()
    entered_b = threading.Event()
    order: list[str] = []

    def worker_a() -> None:
        with guard.slot():
            order.append("a_in")
            hold.set()
            release.wait(timeout=5)
            order.append("a_out")

    def worker_b() -> None:
        with guard.slot():
            order.append("b_in")
            entered_b.set()

    ta = threading.Thread(target=worker_a)
    ta.start()
    assert hold.wait(timeout=5)
    tb = threading.Thread(target=worker_b)
    tb.start()
    # B is blocked while A holds the single slot.
    assert not entered_b.wait(timeout=0.3)
    assert guard.in_flight == 1
    release.set()
    ta.join(timeout=5)
    tb.join(timeout=5)
    assert entered_b.is_set()
    assert order == ["a_in", "a_out", "b_in"]
    assert guard.in_flight == 0


def test_concurrency_guard_in_flight_counter() -> None:
    guard = ConcurrencyGuard(2)
    assert guard.limit == 2
    with guard.slot():
        assert guard.in_flight == 1
        with guard.slot():
            assert guard.in_flight == 2
        assert guard.in_flight == 1
    assert guard.in_flight == 0


def test_concurrency_guard_invalid_limit() -> None:
    with pytest.raises(ValueError):
        ConcurrencyGuard(0)
