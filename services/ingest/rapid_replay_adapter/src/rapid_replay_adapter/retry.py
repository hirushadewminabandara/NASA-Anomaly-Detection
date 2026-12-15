"""Retry policy implementing parent §3.3 for replay-compatible calls."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from functools import wraps
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")


class RetryableError(RuntimeError):
    """Transient failure; optionally carries an honored Retry-After value."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class FatalAuthError(RuntimeError):
    """401/403 credential failure; parent §3.3 forbids retry with same credential."""


def retry(
    *,
    max_attempts: int = 8,
    base_delay_seconds: float = 1.0,
    max_delay_seconds: float = 300.0,
    sleeper: Callable[[float], None] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Full-jitter exponential backoff with at most eight attempts.

    `RetryableError.retry_after`, when supplied, replaces the calculated delay.
    `FatalAuthError` is raised immediately and never retried.
    """

    if max_attempts < 1 or max_attempts > 8:
        raise ValueError("max_attempts must be between 1 and 8")

    def decorate(function: Callable[P, T]) -> Callable[P, T]:
        @wraps(function)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            last_error: BaseException | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return function(*args, **kwargs)
                except FatalAuthError:
                    raise
                except RetryableError as exc:
                    last_error = exc
                    if attempt == max_attempts:
                        break
                    cap = min(max_delay_seconds, base_delay_seconds * (2 ** (attempt - 1)))
                    delay = exc.retry_after if exc.retry_after is not None else jitter(0.0, cap)
                    if delay < 0:
                        delay = 0.0
                    sleeper(delay)
            assert last_error is not None
            raise last_error

        return wrapper

    return decorate
