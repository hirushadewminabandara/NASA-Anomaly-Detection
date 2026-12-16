"""NED live adapter tests against the offline mock TAP server (AC6).

MATCHED with object type / morphology / redshift mapping, empty ->
NO_MATCH_WITHIN_COVERAGE, the parent 3.2 stricter rate + concurrency=1
enforcement, stale snapshot, and the failure states.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CoverageState,
    Morphology,
    PositionCovariance,
    QueryConstraints,
)
from crossmatch.config import CrossmatchConfig, LiveSettings
from crossmatch.live.ned_live import NedLiveAdapter
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"

FIXED_WALL = datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_position() -> CandidatePosition:
    return CandidatePosition(
        ra_deg=150.0,
        dec_deg=2.0,
        covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
        epoch_mjd_tdb=61001.002,
    )


def make_config(endpoint: str) -> CrossmatchConfig:
    config = CrossmatchConfig.load(CONFIG_PATH)
    live = LiveSettings(endpoint=endpoint, table="objdir", release="ned-snapshot",
                        snapshot_max_age_h=24.0)
    config.catalogs["ned"] = replace(config.catalogs["ned"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> NedLiveAdapter:
    config = make_config(server.endpoint)
    return NedLiveAdapter(config, config.catalogs["ned"], **injection)


def test_matched_result_with_type_and_redshift() -> None:
    votable = (FIXTURES / "ned_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))

        assert result.coverage_state is CoverageState.MATCHED
        # 2 of the 3 fixture rows are inside the 10" aperture: a galaxy and a quasar
        assert len(result.matches) == 2
        by_id = {m.catalog_object_id: m for m in result.matches}
        galaxy = by_id["NGC 1234"]
        quasar = by_id["SDSS J100000+020004 Q"]
        assert galaxy.morphology is Morphology.GALAXY  # otype "G"
        assert quasar.morphology is Morphology.POINT   # simple mapping (D10)
        assert galaxy.extra["otype"] == "G"
        assert galaxy.extra["redshift"] == pytest.approx(0.0123)
        assert quasar.extra["redshift"] == pytest.approx(0.045)
        assert result.release == "ned-snapshot"
        assert result.query_manifest_uri.startswith("astra-live://ned/")
        assert result.error is None


def test_empty_result_is_no_match() -> None:
    votable = (FIXTURES / "ned_empty.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE


def test_stale_snapshot_is_not_cached() -> None:
    votable = (FIXTURES / "ned_match.votable").read_bytes()
    headers = {"X-Snapshot-Date": "2026-12-15T00:00:00+00:00"}  # 34 h old > 24 h policy
    with MockTapServer([
        MockResponse(body=votable, headers=headers),
        MockResponse(body=votable, headers=headers),
    ]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.STALE_SNAPSHOT
        assert result.error is not None and "policy age" in result.error
        # Stale results are never cached (staleness is time-dependent).
        second = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(server.requests) == 2


def test_rate_limit_throttles_second_query() -> None:
    votable = (FIXTURES / "ned_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable), MockResponse(body=votable)]) as server:
        clock = FakeClock()
        adapter = make_adapter(server, clock=clock, sleep=clock.sleep,
                               wall_clock=lambda: FIXED_WALL)
        adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        # Different region -> cache miss -> second query hits the rate limiter.
        pos2 = CandidatePosition(
            ra_deg=150.5, dec_deg=2.5,
            covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
            epoch_mjd_tdb=61001.002,
        )
        adapter.query(pos2, 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(clock.sleeps) == 1
        assert clock.sleeps[0] == pytest.approx(1.0)  # 1 query/s (parent 3.2)
        assert len(server.requests) == 2


def test_concurrency_one_is_configured() -> None:
    """Parent 3.2: NED allows ONE automated query at a time. The
    ConcurrencyGuard serialization is unit-tested in test_rate_limiter.py;
    here we verify the adapter is wired with limit=1 from config."""
    with MockTapServer([]) as server:
        adapter = make_adapter(server)
        assert adapter._guard.limit == 1
        assert adapter._guard.in_flight == 0


def test_timeout_is_query_failed() -> None:
    with MockTapServer([MockResponse(delay_s=2.0)]) as server:
        config = make_config(server.endpoint)
        live = replace(config.catalogs["ned"].live, timeout_s=0.5, max_attempts=1)
        config.catalogs["ned"] = replace(config.catalogs["ned"], live=live)
        adapter = NedLiveAdapter(config, config.catalogs["ned"])
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED


def test_429_backoff_then_success() -> None:
    votable = (FIXTURES / "ned_match.votable").read_bytes()
    with MockTapServer([
        MockResponse(status=429, headers={"Retry-After": "0"}, body=b"slow down"),
        MockResponse(body=votable),
    ]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.MATCHED
        assert len(server.requests) == 2


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert len(adapter.critical_events) == 1
        assert len(server.requests) == 1


def test_schema_drift_is_query_failed() -> None:
    votable = (FIXTURES / "ned_drift.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 10.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "required columns" in result.error
