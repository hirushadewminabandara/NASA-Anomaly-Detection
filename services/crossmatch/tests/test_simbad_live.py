"""SIMBAD live adapter tests against the offline mock TAP server (AC6).

Same shape as the Gaia live tests, plus the SIMBAD-specific rules from
parent 3.2: mirror freshness (STALE_SNAPSHOT when a response carries a
snapshot older than the policy age) and the otype -> morphology mapping.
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
from crossmatch.live.simbad_live import SimbadLiveAdapter
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"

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
    live = LiveSettings(endpoint=endpoint, table="simbad.basic", release="simbad-live")
    config.catalogs["simbad"] = replace(config.catalogs["simbad"], mode="live", live=live)
    return config


def make_adapter(server: MockTapServer, **injection) -> SimbadLiveAdapter:
    config = make_config(server.endpoint)
    return SimbadLiveAdapter(config, config.catalogs["simbad"], **injection)


def test_matched_result_with_morphology_mapping() -> None:
    votable = (FIXTURES / "simbad_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))

        assert result.coverage_state is CoverageState.MATCHED
        # 2 of the 3 fixture rows are inside the 5" aperture: a star and a galaxy
        assert len(result.matches) == 2
        by_id = {m.catalog_object_id: m for m in result.matches}
        star = by_id["NAME ASASSN-2026ix"]
        galaxy = by_id["NAME NGC 1234"]
        assert star.morphology is Morphology.POINT
        assert galaxy.morphology is Morphology.GALAXY  # otype "G" -> GALAXY
        assert star.extra["otype"] == "*"
        assert galaxy.extra["main_type"] == "Galaxy"
        assert result.release == "simbad-live"
        assert result.query_manifest_uri.startswith("astra-live://simbad/")
        assert result.error is None


def test_empty_result_is_no_match() -> None:
    votable = (FIXTURES / "simbad_empty.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE


def test_stale_snapshot_is_stale_snapshot_not_pass() -> None:
    votable = (FIXTURES / "simbad_match.votable").read_bytes()
    headers = {"X-SIMBAD-Snapshot-Date": "2026-12-16T00:00:00+00:00"}  # 10 h old
    # Two scripted responses: the stale result is NOT cached, so the second
    # query hits HTTP again (staleness is time-dependent).
    with MockTapServer([
        MockResponse(body=votable, headers=headers),
        MockResponse(body=votable, headers=headers),
    ]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)  # policy age 6 h
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.STALE_SNAPSHOT
        assert result.error is not None and "policy age" in result.error
        # Stale results are never cached (staleness is time-dependent).
        second = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert len(server.requests) == 2


def test_fresh_snapshot_passes() -> None:
    votable = (FIXTURES / "simbad_match.votable").read_bytes()
    headers = {"X-SIMBAD-Snapshot-Date": "2026-12-16T09:30:00+00:00"}  # 30 min old
    with MockTapServer([MockResponse(body=votable, headers=headers)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.MATCHED
        assert result.error is None


def test_403_query_failed_with_critical_event() -> None:
    with MockTapServer([MockResponse(status=403, body=b"forbidden")]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "403" in result.error
        assert len(adapter.critical_events) == 1
        assert adapter.critical_events[0]["status"] == 403


def test_schema_drift_is_query_failed() -> None:
    votable = (FIXTURES / "simbad_drift.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        adapter = make_adapter(server, wall_clock=lambda: FIXED_WALL)
        result = adapter.query(make_position(), 5.0, 61001.002, QueryConstraints(candidate_id="t"))
        assert result.coverage_state is CoverageState.QUERY_FAILED
        assert result.error is not None and "required columns" in result.error
