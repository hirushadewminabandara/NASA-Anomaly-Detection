"""AllWISE live adapter tests against the offline mock TAP server (AC6).

Same shape as the 2MASS live tests, against the AllWISE VOTable fixture.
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
from crossmatch.live.allwise_live import AllwiseLiveAdapter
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
    live = LiveSettings(endpoint=endpoint, table="allwise", release="AllWISE")
    config.catalogs["allwise"] = replace(config.catalogs["allwise"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> AllwiseLiveAdapter:
    config = make_config(server.endpoint)
    return AllwiseLiveAdapter(config, config.catalogs["allwise"], **injection)


def test_matched_result_has_fixture_adapter_shape() -> None:
    votable = (FIXTURES / "allwise_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))

        assert result.coverage_state is CoverageState.MATCHED
        assert len(result.matches) == 1  # the 2nd fixture row is outside 4.0"
        match = result.matches[0]
        assert match.catalog_object_id == "J10000002+0200004"
        assert match.ra_deg == pytest.approx(150.0003)
        assert match.mag == pytest.approx(13.5)
        assert match.mag_band == "W1"
        assert match.morphology is Morphology.POINT
        assert match.extra["w2mpro"] == pytest.approx(12.9)
        assert result.release == "AllWISE"
        assert result.query_manifest_uri.startswith("astra-live://allwise/")
        assert result.error is None


def test_empty_result_is_no_match() -> None:
    votable = (FIXTURES / "allwise_empty.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE


def test_outside_footprint_from_response_contract() -> None:
    votable = (FIXTURES / "allwise_match.votable").read_bytes()
    headers = {"X-Footprint-Status": "outside"}
    with MockTapServer([MockResponse(body=votable, headers=headers)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.OUTSIDE_FOOTPRINT


def test_timeout_is_query_failed() -> None:
    with MockTapServer([MockResponse(delay_s=2.0)]) as server:
        config = make_config(server.endpoint)
        live = replace(config.catalogs["allwise"].live, timeout_s=0.5, max_attempts=1)
        config.catalogs["allwise"] = replace(config.catalogs["allwise"], live=live)
        adapter = AllwiseLiveAdapter(config, config.catalogs["allwise"])
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED


def test_429_backoff_then_success() -> None:
    votable = (FIXTURES / "allwise_match.votable").read_bytes()
    with MockTapServer([
        MockResponse(status=429, headers={"Retry-After": "0"}, body=b"slow down"),
        MockResponse(body=votable),
    ]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.MATCHED
        assert len(server.requests) == 2


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert len(adapter.critical_events) == 1
        assert len(server.requests) == 1


def test_schema_drift_is_query_failed() -> None:
    votable = (FIXTURES / "allwise_drift.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        result = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "required columns" in result.error


def test_cache_hit_skips_http() -> None:
    votable = (FIXTURES / "allwise_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server)
        first = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        second = adapter.query(make_position(), 4.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(server.requests) == 1
        assert second is first
