"""2MASS live adapter tests against the offline mock TAP server (AC6).

Success, empty -> NO_MATCH_WITHIN_COVERAGE, OUTSIDE_FOOTPRINT (conditional
response contract), timeout -> QUERY_FAILED, 429 backoff then success,
403 -> QUERY_FAILED + critical event, schema drift -> QUERY_FAILED, and the
cache hit skipping HTTP.
"""

from __future__ import annotations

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
from crossmatch.live.twomass_live import TwoMassLiveAdapter
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"


def make_position() -> CandidatePosition:
    return CandidatePosition(
        ra_deg=150.0,
        dec_deg=2.0,
        covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
        epoch_mjd_tdb=61001.002,
    )


def make_config(endpoint: str) -> CrossmatchConfig:
    config = CrossmatchConfig.load(CONFIG_PATH)
    live = LiveSettings(endpoint=endpoint, table="twoimp", release="2MASS-PSC")
    config.catalogs["twomass"] = replace(config.catalogs["twomass"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> TwoMassLiveAdapter:
    config = make_config(server.endpoint)
    return TwoMassLiveAdapter(config, config.catalogs["twomass"], **injection)


def test_matched_result_has_fixture_adapter_shape() -> None:
    votable = (FIXTURES / "twomass_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))

        assert result.coverage_state is CoverageState.MATCHED
        assert len(result.matches) == 1  # the 2nd fixture row is outside 2.5"
        match = result.matches[0]
        assert match.catalog_object_id == "J10000001+0200002"
        assert match.ra_deg == pytest.approx(150.0002)
        assert match.mag == pytest.approx(14.5)
        assert match.mag_band == "K"
        assert match.morphology is Morphology.POINT
        assert match.extra["j_m"] == pytest.approx(15.2)
        assert match.extra["h_m"] == pytest.approx(14.8)
        assert result.release == "2MASS-PSC"
        assert result.query_manifest_uri.startswith("astra-live://twomass/")
        assert result.error is None


def test_empty_result_is_no_match() -> None:
    votable = (FIXTURES / "twomass_empty.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE
        assert result.matches == ()


def test_outside_footprint_from_response_contract() -> None:
    votable = (FIXTURES / "twomass_match.votable").read_bytes()
    headers = {"X-Footprint-Status": "outside"}
    with MockTapServer([MockResponse(body=votable, headers=headers)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.OUTSIDE_FOOTPRINT
        assert result.error is not None and "footprint" in result.error.lower()


def test_timeout_is_query_failed() -> None:
    with MockTapServer([MockResponse(delay_s=2.0)]) as server:
        config = make_config(server.endpoint)
        live = replace(config.catalogs["twomass"].live, timeout_s=0.5, max_attempts=1)
        config.catalogs["twomass"] = replace(config.catalogs["twomass"], live=live)
        adapter = TwoMassLiveAdapter(config, config.catalogs["twomass"])
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error


def test_429_backoff_then_success() -> None:
    votable = (FIXTURES / "twomass_match.votable").read_bytes()
    with MockTapServer([
        MockResponse(status=429, headers={"Retry-After": "0"}, body=b"slow down"),
        MockResponse(body=votable),
    ]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.MATCHED
        assert len(server.requests) == 2


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "403" in result.error
        assert len(adapter.critical_events) == 1
        assert adapter.critical_events[0]["status"] == 403
        assert len(server.requests) == 1  # no retry on auth failure


def test_schema_drift_is_query_failed() -> None:
    votable = (FIXTURES / "twomass_drift.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "required columns" in result.error


def test_cache_hit_skips_http() -> None:
    votable = (FIXTURES / "twomass_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        first = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        second = adapter.query(make_position(), 2.5, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(server.requests) == 1
        assert second is first
