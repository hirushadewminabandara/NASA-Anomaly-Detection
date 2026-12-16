"""MPC live adapter tests against the offline mock HTTP server (AC6).

The parent 3.2 rules are the heart of these tests: resolve by designation
when available; missing covariance or stale ephemeris -> SCREENING_UNAVAILABLE
(via QUERY_FAILED / STALE_SNAPSHOT); a definitive 404 -> genuine no-match;
and NEVER SCREENED_CLEAR (NO_MATCH_WITHIN_COVERAGE) without a fresh
ephemeris + covariance.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CoverageState,
    Hypothesis,
    PositionCovariance,
    QueryConstraints,
)
from crossmatch.config import CrossmatchConfig, LiveSettings
from crossmatch.live.mpc_live import MpcLiveAdapter
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"

# Fixed wall clock: 2026-12-16T10:00:00Z = MJD 61390.4167 (MJD epoch
# 1858-11-17T00:00:00Z, tool-computed).
# mpc_orb.json elements.MJD 61390.0 -> ~10.0 h old (fresh, < 24 h policy).
# mpc_orb_stale.json elements.MJD 61290.0 -> ~2410 h old (stale).
FIXED_WALL = datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc)


def make_position() -> CandidatePosition:
    return CandidatePosition(
        ra_deg=150.0,
        dec_deg=2.0,
        covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
        epoch_mjd_tdb=61001.002,
    )


def make_config(endpoint: str) -> CrossmatchConfig:
    config = CrossmatchConfig.load(CONFIG_PATH)
    live = LiveSettings(endpoint=endpoint, release="mpc-live", snapshot_max_age_h=24.0)
    config.catalogs["mpc"] = replace(config.catalogs["mpc"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> MpcLiveAdapter:
    config = make_config(server.endpoint)
    return MpcLiveAdapter(config, config.catalogs["mpc"], **injection)


def constraints(designation: str = "2024 AB12") -> QueryConstraints:
    return QueryConstraints(candidate_id="t", designation=designation)


def test_matched_with_fresh_ephemeris_and_covariance() -> None:
    body = (FIXTURES / "mpc_orb.json").read_bytes()
    with MockTapServer([MockResponse(body=body)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints())

        assert result.coverage_state is CoverageState.MATCHED
        assert len(result.matches) == 1
        match = result.matches[0]
        assert match.catalog_object_id == "2024 AB12"
        assert match.hypothesis is Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT
        assert match.extra["H"] == pytest.approx(18.5)
        assert match.extra["G"] == pytest.approx(0.15)
        # PoC: the resolved match carries the candidate position (ephemeris
        # propagation is a documented follow-up, scope note D11).
        assert match.ra_deg == pytest.approx(150.0)
        assert match.dec_deg == pytest.approx(2.0)
        assert result.release == "mpc-live"
        assert result.query_manifest_uri.startswith("astra-live://mpc/")
        assert result.error is None


def test_no_designation_is_query_failed_and_never_clears() -> None:
    """Parent 3.2: position-only without a designation cannot resolve an
    ephemeris -> SCREENING_UNAVAILABLE, never automatic clearance."""
    with MockTapServer([]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002,
                               QueryConstraints(candidate_id="t", designation=""))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "designation" in result.error.lower()
        assert result.coverage_state is not CoverageState.NO_MATCH_WITHIN_COVERAGE
        assert len(server.requests) == 0  # no HTTP without a designation


def test_missing_covariance_is_query_failed() -> None:
    body = (FIXTURES / "mpc_orb_nocov.json").read_bytes()
    with MockTapServer([MockResponse(body=body)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints("2024 EF56"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "covariance" in result.error.lower()
        assert result.coverage_state is not CoverageState.NO_MATCH_WITHIN_COVERAGE


def test_stale_ephemeris_is_stale_snapshot() -> None:
    body = (FIXTURES / "mpc_orb_stale.json").read_bytes()
    with MockTapServer([MockResponse(body=body)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints("2024 CD34"))
        assert result.coverage_state is CoverageState.STALE_SNAPSHOT
        assert result.error is not None and "policy age" in result.error
        assert result.coverage_state is not CoverageState.NO_MATCH_WITHIN_COVERAGE


def test_404_is_genuine_no_match() -> None:
    """A definitive not-found is a genuine no-match (-> SCREENED_CLEAR),
    NOT a missing-covariance case."""
    with MockTapServer([MockResponse(status=404, body=b"not found")]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints("9999 ZZ99"))
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE
        assert result.error is None
        assert len(server.requests) == 1


def test_timeout_is_query_failed() -> None:
    with MockTapServer([MockResponse(delay_s=2.0)]) as server:
        config = make_config(server.endpoint)
        live = replace(config.catalogs["mpc"].live, timeout_s=0.5, max_attempts=1)
        config.catalogs["mpc"] = replace(config.catalogs["mpc"], live=live)
        adapter = MpcLiveAdapter(config, config.catalogs["mpc"], wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints())
        assert result.coverage_state is CoverageState.QUERY_FAILED


def test_429_backoff_then_success() -> None:
    body = (FIXTURES / "mpc_orb.json").read_bytes()
    with MockTapServer([
        MockResponse(status=429, headers={"Retry-After": "0"}, body=b"slow down"),
        MockResponse(body=body),
    ]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints())
        assert result.coverage_state is CoverageState.MATCHED
        assert len(server.requests) == 2


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints())
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert len(adapter.critical_events) == 1
        assert len(server.requests) == 1


def test_malformed_json_is_query_failed() -> None:
    with MockTapServer([MockResponse(body=b"<html>not json</html>")]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, constraints())
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "JSON" in result.error


def test_aperture_mirrors_fixture_formula() -> None:
    """Parent 3.7 MPC aperture with dt = 0 (mirrors the fixture MpcAdapter)."""
    with MockTapServer([]) as server:
        adapter = make_adapter(server)
        position = make_position()
        var_ra = position.covariance.var_ra_arcsec2
        var_dec = position.covariance.var_dec_arcsec2
        sig_ast = math.sqrt(max(0.0, (var_ra + var_dec) / 2.0))
        sig_eph = adapter._cfg.ephemeris_sky_sigma_arcsec
        expected = 5.0 * math.sqrt(sig_ast * sig_ast + sig_eph * sig_eph)
        expected = max(adapter._cfg.aperture_min_arcsec,
                       min(adapter._cfg.aperture_max_arcsec, expected))
        assert adapter.search_radius_arcsec(position, QueryConstraints()) == pytest.approx(expected)


def test_cache_hit_skips_http() -> None:
    body = (FIXTURES / "mpc_orb.json").read_bytes()
    with MockTapServer([MockResponse(body=body)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        first = adapter.query(make_position(), 5.0, 61001.002, constraints())
        second = adapter.query(make_position(), 5.0, 61001.002, constraints())
        assert len(server.requests) == 1
        assert second is first
