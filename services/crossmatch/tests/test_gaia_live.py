"""Gaia DR4 live adapter tests against the offline mock TAP server (AC6).

Covers: MATCHED with the fixture-adapter match shape, empty ->
NO_MATCH_WITHIN_COVERAGE (3.2: a failed query is QUERY_FAILED, not
no-match), timeout -> QUERY_FAILED, 429 backoff-then-success, 403 ->
QUERY_FAILED + critical health event, schema drift -> QUERY_FAILED,
cache hit skips HTTP, and the 1 query/s rate budget.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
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
from crossmatch.live.gaia_dr4_live import GaiaDR4LiveAdapter
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_position(ra: float = 150.0, dec: float = 2.0) -> CandidatePosition:
    return CandidatePosition(
        ra_deg=ra,
        dec_deg=dec,
        covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
        epoch_mjd_tdb=61001.002,
    )


def make_config(endpoint: str) -> CrossmatchConfig:
    config = CrossmatchConfig.load(CONFIG_PATH)
    live = LiveSettings(endpoint=endpoint, table="gaiadr4.gaia_source", release="DR4")
    config.catalogs["gaia_dr4"] = replace(config.catalogs["gaia_dr4"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> GaiaDR4LiveAdapter:
    config = make_config(server.endpoint)
    return GaiaDR4LiveAdapter(config, config.catalogs["gaia_dr4"], **injection)


def test_matched_result_has_fixture_adapter_shape() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))

        assert result.coverage_state is CoverageState.MATCHED
        assert len(result.matches) == 1  # the 2nd fixture row is outside 1.5"
        match = result.matches[0]
        assert match.catalog_object_id == "4273057936587503104"
        assert match.ra_deg == pytest.approx(150.0001)
        assert match.dec_deg == pytest.approx(2.00005)
        assert match.mag == pytest.approx(15.5)
        assert match.mag_band == "G"
        assert match.ref_epoch == pytest.approx(2017.5)  # READ, never inferred (3.2)
        assert match.pmra_mas_yr == pytest.approx(-10.5)
        assert match.pmdec_mas_yr == pytest.approx(-20.25)
        assert match.parallax_mas == pytest.approx(0.5)
        assert match.parallax_err_mas == pytest.approx(0.03)
        assert match.morphology is Morphology.POINT
        # documented scaffold default: covariance = systematic floor
        floor_sq = 0.001**2  # config.example.yaml systematic_floor_arcsec
        assert match.position_covariance.var_ra_arcsec2 == pytest.approx(floor_sq)
        assert result.release == "DR4"
        assert result.response_sha256 == hashlib.sha256(votable).hexdigest()
        assert result.query_manifest_uri.startswith("astra-live://gaia_dr4/")
        assert result.retrieved_at is not None
        assert result.error is None
        assert result.footprint["ra_deg"] == pytest.approx(150.0)


def test_empty_result_is_no_match_not_query_failed() -> None:
    votable = (FIXTURES / "gaia_empty.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        # 3.2: "Failed query is QUERY_FAILED, not no-match" - and the
        # converse: an empty result within coverage is NO_MATCH.
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE
        assert result.matches == ()
        assert result.error is None


def test_timeout_is_query_failed() -> None:
    with MockTapServer([MockResponse(delay_s=2.0)]) as server:
        config = make_config(server.endpoint)
        live = replace(config.catalogs["gaia_dr4"].live, timeout_s=0.5, max_attempts=1)
        config.catalogs["gaia_dr4"] = replace(config.catalogs["gaia_dr4"], live=live)
        adapter = GaiaDR4LiveAdapter(config, config.catalogs["gaia_dr4"])
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error  # reason recorded, never silent


def test_429_backoff_then_success() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    with MockTapServer([
        MockResponse(status=429, headers={"Retry-After": "0"}, body=b"slow down"),
        MockResponse(body=votable),
    ]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.MATCHED
        assert len(server.requests) == 2  # retried after the 429 (3.3)


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "403" in result.error
        assert len(adapter.critical_events) == 1
        assert adapter.critical_events[0]["status"] == 403
        assert adapter.critical_events[0]["catalog"] == "gaia_dr4"
        assert len(server.requests) == 1  # no retry on auth failure (3.3)


def test_schema_drift_is_query_failed() -> None:
    votable = (FIXTURES / "gaia_drift.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None
        assert "required columns" in result.error  # never coerced silently (3.2)


def test_cache_hit_skips_http() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        first = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        second = adapter.query(make_position(), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(server.requests) == 1  # release+ADQL+region cache (3.2)
        assert second is first


def test_rate_limiter_throttles_second_query() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable), MockResponse(body=votable)]) as server:
        clock = FakeClock()
        adapter = make_adapter(server, clock=clock, sleep=clock.sleep)
        adapter.query(make_position(150.0), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        adapter.query(make_position(150.5), 1.5, 61001.002, QueryConstraints(candidate_id="t"))
        # 1 query/s budget (3.2): the second query waits ~1 s (recorded, not real)
        assert len(clock.sleeps) == 1
        assert clock.sleeps[0] == pytest.approx(1.0)
        assert len(server.requests) == 2
