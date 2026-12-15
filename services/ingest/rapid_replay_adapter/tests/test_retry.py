"""Retry policy tests implementing parent §3.3 (full-jitter, max 8 attempts)."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from rapid_replay_adapter.retry import FatalAuthError, RetryableError, retry


def build_failing(
    failures: int,
    *,
    max_attempts: int = 8,
    base_delay_seconds: float = 1.0,
    exc_factory: Callable[[], BaseException] | None = None,
) -> tuple[Callable[[], object], dict[str, int], list[float]]:
    """Return (fn, calls, delays) where fn fails `failures` times first."""

    calls = {"n": 0}
    delays: list[float] = []

    def sleeper(delay: float) -> None:
        delays.append(delay)

    @retry(
        max_attempts=max_attempts,
        base_delay_seconds=base_delay_seconds,
        max_delay_seconds=300.0,
        sleeper=sleeper,
        jitter=lambda low, high: high,
    )
    def fn() -> str:
        calls["n"] += 1
        if calls["n"] <= failures:
            raise (exc_factory() if exc_factory else RetryableError("transient"))
        return "ok"

    return fn, calls, delays


def test_success_on_first_attempt_never_sleeps() -> None:
    fn, calls, delays = build_failing(0)
    assert fn() == "ok"
    assert calls["n"] == 1
    assert delays == []


def test_retries_transient_failures_then_succeeds() -> None:
    fn, calls, delays = build_failing(3)
    assert fn() == "ok"
    assert calls["n"] == 4
    assert len(delays) == 3


def test_full_jitter_uses_exponential_caps() -> None:
    # jitter is pinned to its upper bound, so delays equal the cap sequence.
    fn, _, delays = build_failing(3)
    fn()
    assert delays == [1.0, 2.0, 4.0]


def test_retry_after_replaces_calculated_delay() -> None:
    fn, calls, delays = build_failing(
        1, exc_factory=lambda: RetryableError("slow down", retry_after=5.0)
    )
    fn()
    assert calls["n"] == 2
    assert delays == [5.0]


def test_negative_retry_after_is_clamped_to_zero() -> None:
    fn, _, delays = build_failing(
        1, exc_factory=lambda: RetryableError("bad header", retry_after=-5.0)
    )
    fn()
    assert delays == [0.0]


def test_fatal_auth_error_is_never_retried() -> None:
    fn, calls, delays = build_failing(5, exc_factory=FatalAuthError)
    with pytest.raises(FatalAuthError):
        fn()
    assert calls["n"] == 1
    assert delays == []


def test_exhausts_at_most_eight_attempts() -> None:
    fn, calls, delays = build_failing(99)
    with pytest.raises(RetryableError, match="transient"):
        fn()
    assert calls["n"] == 8
    assert len(delays) == 7


def test_delay_is_capped_at_max_delay_seconds() -> None:
    fn, _, delays = build_failing(5, base_delay_seconds=100.0)
    fn()
    assert delays == [100.0, 200.0, 300.0, 300.0, 300.0]


@pytest.mark.parametrize("max_attempts", [0, -1, 9, 100])
def test_invalid_max_attempts_is_rejected(max_attempts: int) -> None:
    with pytest.raises(ValueError, match="between 1 and 8"):

        @retry(max_attempts=max_attempts)
        def fn() -> None:
            return None

        fn()


def test_decorator_preserves_function_metadata() -> None:
    @retry(max_attempts=2)
    def named_operation() -> str:
        """Docstring stays."""
        return "ok"

    assert named_operation.__name__ == "named_operation"
    assert named_operation.__doc__ == "Docstring stays."
    assert named_operation() == "ok"