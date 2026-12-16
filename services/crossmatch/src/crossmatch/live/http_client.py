"""HTTP client with the parent section 3.3 retry policy + circuit breaker.

Retryable (3.3 row 1): 408, 425, 429, 500, 502, 503, 504 + network errors
(connection reset / timeout). Full-jitter backoff: delay = rng.uniform(0,
min(300, 2**(attempt-1))); ``Retry-After`` honored even beyond the 300 s
cap. At most 8 attempts.

Non-retryable (3.3 row 2): 400, 404, 413, 422 -> typed error, no retry.
Auth (3.3 row 3): 401/403 -> stop the affected credential scope (no retry),
emit a critical health event (``on_auth_failure`` hook), retain the
checkpoint (nothing to rotate or guess automatically).

Circuit breaker (3.3 "Provider unavailable"): opens after 5 failures in a
60 s window, half-open after 60 s (one probe), closes on probe success.

Stdlib-only (urllib.request). The transport is injectable (``opener``) so
the retry/jitter/breaker logic is unit-testable without sockets; the live
adapters use the real urllib transport against the offline mock server.
"""

from __future__ import annotations

import random
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

RETRYABLE_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
NO_RETRY_STATUSES = frozenset({400, 404, 413, 422})
AUTH_STATUSES = frozenset({401, 403})
MAX_DELAY_CAP_S = 300.0
DEFAULT_MAX_ATTEMPTS = 8


class HttpError(RuntimeError):
    """Typed HTTP failure. ``auth_failure`` marks 401/403 (critical scope)."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retryable: bool = False,
        auth_failure: bool = False,
        body: str = "",
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.auth_failure = auth_failure
        self.body = body


class CircuitOpenError(HttpError):
    """Raised when the circuit breaker is open (fast-fail, no attempt)."""

    def __init__(self, retry_after_s: float) -> None:
        super().__init__(
            f"circuit breaker open; half-open probe in {retry_after_s:.1f}s",
            retryable=False,
        )
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


class CircuitBreaker:
    """5 failures / 60 s window -> open; half-open after 60 s (3.3)."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        window_s: float = 60.0,
        half_open_after_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._window_s = window_s
        self._half_open_after_s = half_open_after_s
        self._clock = clock
        self._failures: deque[float] = deque()
        self._state = "closed"
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        return self._state

    def allow_request(self) -> bool:
        now = self._clock()
        if self._state == "closed":
            return True
        if self._state == "open":
            assert self._opened_at is not None
            if now - self._opened_at >= self._half_open_after_s:
                self._state = "half_open"
                return True  # single probe allowed
            return False
        # half_open: allow the probe.
        return True

    def retry_after_s(self) -> float:
        if self._state != "open" or self._opened_at is None:
            return 0.0
        return max(0.0, self._opened_at + self._half_open_after_s - self._clock())

    def record_failure(self) -> None:
        now = self._clock()
        if self._state == "half_open":
            self._open(now)
            return
        self._failures.append(now)
        while self._failures and now - self._failures[0] > self._window_s:
            self._failures.popleft()
        if len(self._failures) >= self._failure_threshold:
            self._open(now)

    def record_success(self) -> None:
        if self._state == "half_open":
            self._state = "closed"
            self._failures.clear()
            self._opened_at = None

    def _open(self, now: float) -> None:
        self._state = "open"
        self._opened_at = now


def _default_opener(
    method: str, url: str, data: bytes | None, headers: dict[str, str] | None, timeout_s: float
) -> tuple[int, dict[str, str], bytes]:
    """urllib transport. HTTPError statuses come back as (status, headers,
    body); network errors propagate as OSError/URLError for retry logic."""
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}, exc.read()


def _parse_retry_after(headers: dict[str, str]) -> float | None:
    # HTTP headers are case-insensitive; the real urllib opener lowercases
    # them, but scripted/injected transports may not.
    raw = headers.get("retry-after")
    if raw is None:
        raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = float(raw.strip())
    except (ValueError, AttributeError):
        return None
    return value if value >= 0.0 else None


class HttpClient:
    """Section 3.3 retry policy + circuit breaker over an injectable opener."""

    def __init__(
        self,
        *,
        timeout_s: float = 30.0,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        breaker: CircuitBreaker | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
        on_auth_failure: Callable[[int], None] | None = None,
        opener: Callable[[str, str, bytes | None, dict[str, str] | None, float], tuple[int, dict[str, str], bytes]] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")
        self._timeout_s = timeout_s
        self._max_attempts = max_attempts
        self._breaker = breaker or CircuitBreaker(clock=clock)
        self._clock = clock
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._on_auth_failure = on_auth_failure
        self._opener = opener or _default_opener
        #: Delay per attempt (seconds), observable for tests/reports.
        self.attempt_delays: list[float] = []

    @property
    def breaker(self) -> CircuitBreaker:
        return self._breaker

    def request(
        self, method: str, url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None
    ) -> HttpResponse:
        last_error: HttpError | None = None
        for attempt in range(1, self._max_attempts + 1):
            if not self._breaker.allow_request():
                raise CircuitOpenError(self._breaker.retry_after_s())
            try:
                status, resp_headers, body = self._opener(method, url, data, headers, self._timeout_s)
            except OSError as exc:  # URLError, socket timeout, connection reset
                self._breaker.record_failure()
                last_error = HttpError(
                    f"network error on attempt {attempt}/{self._max_attempts}: {exc}",
                    retryable=True,
                )
                if attempt == self._max_attempts:
                    raise last_error from exc
                self._sleep_after_jitter(attempt)
                continue

            if status in AUTH_STATUSES:
                # 3.3: stop the affected credential scope, emit a critical
                # health event, retain the checkpoint. No retry, no rotation.
                self._breaker.record_failure()
                if self._on_auth_failure is not None:
                    self._on_auth_failure(status)
                raise HttpError(
                    f"authentication/authorization failure (HTTP {status}): "
                    "credential scope stopped; critical health event emitted",
                    status=status,
                    auth_failure=True,
                    body=body.decode("utf-8", errors="replace")[:500],
                )

            if status in RETRYABLE_STATUSES:
                self._breaker.record_failure()
                last_error = HttpError(
                    f"retryable HTTP {status} on attempt {attempt}/{self._max_attempts}",
                    status=status,
                    retryable=True,
                    body=body.decode("utf-8", errors="replace")[:500],
                )
                if attempt == self._max_attempts:
                    raise last_error
                self._sleep_after_jitter(attempt, retry_after=_parse_retry_after(resp_headers))
                continue

            if status in NO_RETRY_STATUSES or status >= 400:
                raise HttpError(
                    f"HTTP {status} is not retryable (3.3 row 2)",
                    status=status,
                    retryable=False,
                    body=body.decode("utf-8", errors="replace")[:500],
                )

            self._breaker.record_success()
            return HttpResponse(status=status, headers=resp_headers, body=body)

        # Unreachable (loop either returns or raises), but keep the type happy.
        raise last_error or HttpError("request failed without a response")

    def _sleep_after_jitter(self, attempt: int, retry_after: float | None = None) -> None:
        """Full jitter within min(300, 2**(attempt-1)); Retry-After honored
        even beyond the cap (3.3 row 1)."""
        cap = min(MAX_DELAY_CAP_S, 2.0 ** (attempt - 1))
        jitter = self._rng.uniform(0.0, cap)
        delay = max(retry_after, jitter) if retry_after is not None else jitter
        self.attempt_delays.append(delay)
        self._sleep(delay)
