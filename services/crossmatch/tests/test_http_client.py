"""HTTP client tests: parent section 3.3 retry policy + circuit breaker.

Scripted transport (no sockets): the REAL retry/jitter/breaker code runs;
only the network is scripted. Full jitter bounds, Retry-After honored beyond
the 300 s cap, non-retryable 4xx, 401/403 critical scope stop, max 8
attempts, and the 5-failures/60 s breaker with a half-open probe.
"""

from __future__ import annotations

import random

import pytest

from crossmatch.live.http_client import (
    CircuitBreaker,
    CircuitOpenError,
    HttpClient,
    HttpError,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class ScriptedTransport:
    """Pop scripted (status, headers, body) responses; record calls.

    A list item that is an Exception instance is raised (network error).
    """

    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, data, headers, timeout):
        self.calls.append({"method": method, "url": url, "data": data, "headers": headers, "timeout": timeout})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        status, resp_headers, body = item
        return status, resp_headers, body


def ok(body: bytes = b"ok") -> tuple:
    return (200, {}, body)


def status(code: int, headers: dict | None = None, body: bytes = b"err") -> tuple:
    return (code, headers or {}, body)


def make_client(responses: list, *, clock: FakeClock | None = None, **kwargs) -> tuple[HttpClient, ScriptedTransport, FakeClock]:
    transport = ScriptedTransport(responses)
    clock = clock or FakeClock()
    kwargs.setdefault("rng", random.Random(42))
    client = HttpClient(clock=clock, sleep=clock.sleep, opener=transport, **kwargs)
    return client, transport, clock


def test_retryable_503_then_success() -> None:
    client, transport, clock = make_client([status(503), ok()])
    resp = client.request("GET", "http://x/tap/sync")
    assert resp.status == 200
    assert len(transport.calls) == 2
    assert len(client.attempt_delays) == 1
    # full jitter within min(300, 2**(attempt-1)) = [0, 1] for attempt 1
    assert 0.0 <= client.attempt_delays[0] <= 1.0


def test_retry_after_honored_beyond_the_cap() -> None:
    client, transport, clock = make_client([status(429, {"Retry-After": "400"}), ok()])
    client.request("GET", "http://x/tap/sync")
    # 3.3: "honor Retry-After even beyond cap" - 400 > 300 s cap
    assert client.attempt_delays[0] >= 400.0
    assert clock.sleeps == [client.attempt_delays[0]]


def test_400_is_not_retried() -> None:
    client, transport, clock = make_client([status(400)])
    with pytest.raises(HttpError) as excinfo:
        client.request("GET", "http://x/tap/sync")
    assert excinfo.value.status == 400
    assert excinfo.value.retryable is False
    assert len(transport.calls) == 1


def test_401_stops_scope_and_emits_critical_event() -> None:
    events: list[int] = []
    client, transport, clock = make_client([status(401)], on_auth_failure=events.append)
    with pytest.raises(HttpError) as excinfo:
        client.request("GET", "http://x/tap/sync")
    assert excinfo.value.auth_failure is True
    assert events == [401]  # critical health event hook fired
    assert len(transport.calls) == 1  # no retry on auth failure


def test_max_attempts_exhausted() -> None:
    # Isolate the attempt cap from the breaker (which legitimately opens
    # after 5 failures/60 s - covered separately below).
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=100, clock=clock)
    client, transport, _ = make_client([status(503)] * 8, breaker=breaker, clock=clock)
    with pytest.raises(HttpError) as excinfo:
        client.request("GET", "http://x/tap/sync")
    assert excinfo.value.retryable is True
    assert len(transport.calls) == 8  # 3.3: at most 8 attempts


def test_network_error_is_retried() -> None:
    client, transport, clock = make_client([OSError("connection reset"), ok()])
    resp = client.request("GET", "http://x/tap/sync")
    assert resp.status == 200
    assert len(transport.calls) == 2


def test_full_jitter_bounds_per_attempt() -> None:
    client, transport, clock = make_client([status(500)] * 3 + [ok()], rng=random.Random(7))
    client.request("GET", "http://x/tap/sync")
    delays = client.attempt_delays
    assert len(delays) == 3
    for attempt, delay in enumerate(delays, start=1):
        assert 0.0 <= delay <= min(300.0, 2.0 ** (attempt - 1))


def test_circuit_breaker_opens_and_half_opens() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(clock=clock)
    transport = ScriptedTransport([status(503)] * 5 + [ok()])
    client = HttpClient(max_attempts=1, clock=clock, sleep=clock.sleep,
                        opener=transport, breaker=breaker)
    for _ in range(5):
        with pytest.raises(HttpError):
            client.request("GET", "http://x/tap/sync")
    assert breaker.state == "open"  # 5 failures / 60 s window
    with pytest.raises(CircuitOpenError):
        client.request("GET", "http://x/tap/sync")  # fast-fail, no transport call
    clock.now += 60.0  # half-open after 60 s
    resp = client.request("GET", "http://x/tap/sync")  # probe
    assert resp.status == 200
    assert breaker.state == "closed"  # probe success closes the breaker


def test_breaker_probe_failure_reopens() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(clock=clock)
    transport = ScriptedTransport([status(503)] * 5 + [status(503), ok()])
    client = HttpClient(max_attempts=1, clock=clock, sleep=clock.sleep,
                        opener=transport, breaker=breaker)
    for _ in range(5):
        with pytest.raises(HttpError):
            client.request("GET", "http://x/tap/sync")
    assert breaker.state == "open"
    clock.now += 60.0
    with pytest.raises(HttpError):
        client.request("GET", "http://x/tap/sync")  # half-open probe fails
    assert breaker.state == "open"  # re-opened, not closed
