"""Adapter tests: fixture addressing, validation, aperture filtering, Gaia
epoch rules, MPC aperture formula, manifests and response hashes."""

from __future__ import annotations

import hashlib
import json
import math
import shutil

import pytest

from conftest import (
    CANDIDATE_DIR,
    CONFIRMED_ID,
    MOVER_ID,
    NOMATCH_ID,
    load_config_with_fixture_dir,
)
from crossmatch.adapters import FixtureError, build_adapters
from crossmatch.adapter_protocol import CandidatePosition, CoverageState, PositionCovariance
from crossmatch.engine import load_candidate

REQUIRED_KEYS = {
    "gaia_dr4", "twomass", "allwise", "ned", "simbad", "mpc",
}


def test_build_adapters_covers_all_required_catalogs(config):
    adapters = build_adapters(config)
    assert set(adapters) == REQUIRED_KEYS


def test_gaia_fixture_round_trip(config):
    adapters = build_adapters(config)
    candidate = load_candidate(CANDIDATE_DIR / f"{CONFIRMED_ID}.json")
    result = adapters["gaia_dr4"].query(
        candidate.position, 1.5, candidate.position.epoch_mjd_tdb,
        __import__("crossmatch.adapter_protocol", fromlist=["QueryConstraints"]).QueryConstraints(
            filters=candidate.filters, candidate_id=CONFIRMED_ID
        ),
    )
    assert result.coverage_state is CoverageState.MATCHED
    assert result.release == "DR4"
    assert len(result.matches) == 1
    match = result.matches[0]
    assert match.catalog_object_id == "4124798812345678976"
    assert match.ref_epoch == 2017.5
    assert match.pmra_mas_yr == 12.0
    # Manifest + hash point at the authoritative fixture bytes.
    fixture_path = CANDIDATE_DIR.parent / "catalogs" / f"gaia_dr4_{CONFIRMED_ID}.json"
    assert result.response_sha256 == hashlib.sha256(fixture_path.read_bytes()).hexdigest()
    assert result.query_manifest_uri.endswith(f"gaia_dr4_{CONFIRMED_ID}.json")
    assert result.query_manifest_uri.startswith("astra-fixture://")


def test_no_match_fixture_has_no_matches(config):
    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(config)
    for key in REQUIRED_KEYS:
        result = adapters[key].query(
            CandidatePosition(0.0, 0.0, PositionCovariance(0.0025, 0.0, 0.0021), 60000.0),
            5.0,
            60000.0,
            QueryConstraints(filters=(), candidate_id=NOMATCH_ID),
        )
        assert result.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE, key
        assert result.matches == (), key


def test_missing_fixture_raises(config):
    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(config)
    with pytest.raises(FixtureError, match="missing fixture"):
        adapters["gaia_dr4"].query(
            CandidatePosition(0.0, 0.0, PositionCovariance(0.0025, 0.0, 0.0021), 60000.0),
            1.5,
            60000.0,
            QueryConstraints(filters=(), candidate_id="00000000-0000-0000-0000-000000000000"),
        )


def test_fixture_catalog_mismatch_raises(tmp_path):
    shutil.copytree(CANDIDATE_DIR.parent, tmp_path / "fixtures")
    cfg = load_config_with_fixture_dir(tmp_path / "fixtures")
    fixture = tmp_path / "fixtures" / "catalogs" / f"gaia_dr4_{CONFIRMED_ID}.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    raw["catalog"] = "twomass"  # deliberate mismatch
    fixture.write_text(json.dumps(raw), encoding="utf-8")

    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(cfg)
    with pytest.raises(FixtureError, match="catalog"):
        adapters["gaia_dr4"].query(
            CandidatePosition(150.0, 2.0, PositionCovariance(0.0025, 0.0, 0.0021), 61021.375),
            1.5,
            61021.375,
            QueryConstraints(filters=(), candidate_id=CONFIRMED_ID),
        )


def test_gaia_matched_fixture_requires_ref_epoch(tmp_path):
    shutil.copytree(CANDIDATE_DIR.parent, tmp_path / "fixtures")
    cfg = load_config_with_fixture_dir(tmp_path / "fixtures")
    fixture = tmp_path / "fixtures" / "catalogs" / f"gaia_dr4_{CONFIRMED_ID}.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    raw["matches"][0]["ref_epoch"] = None  # Gaia epoch is read, never inferred
    fixture.write_text(json.dumps(raw), encoding="utf-8")

    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(cfg)
    with pytest.raises(FixtureError, match="ref_epoch"):
        adapters["gaia_dr4"].query(
            CandidatePosition(150.0, 2.0, PositionCovariance(0.0025, 0.0, 0.0021), 61021.375),
            1.5,
            61021.375,
            QueryConstraints(filters=(), candidate_id=CONFIRMED_ID),
        )


def test_gaia_ref_epoch_must_match_release(tmp_path):
    shutil.copytree(CANDIDATE_DIR.parent, tmp_path / "fixtures")
    cfg = load_config_with_fixture_dir(tmp_path / "fixtures")
    fixture = tmp_path / "fixtures" / "catalogs" / f"gaia_dr4_{CONFIRMED_ID}.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    raw["matches"][0]["ref_epoch"] = 2016.0  # DR3 epoch on a DR4 fixture
    fixture.write_text(json.dumps(raw), encoding="utf-8")

    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(cfg)
    with pytest.raises(FixtureError, match="inconsistent"):
        adapters["gaia_dr4"].query(
            CandidatePosition(150.0, 2.0, PositionCovariance(0.0025, 0.0, 0.0021), 61021.375),
            1.5,
            61021.375,
            QueryConstraints(filters=(), candidate_id=CONFIRMED_ID),
        )


def test_invalid_coverage_state_raises(tmp_path):
    shutil.copytree(CANDIDATE_DIR.parent, tmp_path / "fixtures")
    cfg = load_config_with_fixture_dir(tmp_path / "fixtures")
    fixture = tmp_path / "fixtures" / "catalogs" / f"ned_{NOMATCH_ID}.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    raw["coverage_state"] = "SOMETHING_ELSE"
    fixture.write_text(json.dumps(raw), encoding="utf-8")

    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(cfg)
    with pytest.raises(FixtureError, match="coverage_state"):
        adapters["ned"].query(
            CandidatePosition(210.0, -33.0, PositionCovariance(0.0025, 0.0, 0.0021), 60000.0),
            5.0,
            60000.0,
            QueryConstraints(filters=(), candidate_id=NOMATCH_ID),
        )


def test_out_of_aperture_matches_are_filtered(tmp_path):
    """A MATCHED fixture whose match sits outside the aperture yields no
    matches (the adapter is the only place retrieval filtering happens)."""
    shutil.copytree(CANDIDATE_DIR.parent, tmp_path / "fixtures")
    cfg = load_config_with_fixture_dir(tmp_path / "fixtures")
    fixture = tmp_path / "fixtures" / "catalogs" / f"gaia_dr4_{CONFIRMED_ID}.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    # Move the match 10 arcsec away in RA - far outside the 1.5" aperture.
    raw["matches"][0]["ra_deg"] += 10.0 / 3600.0
    fixture.write_text(json.dumps(raw), encoding="utf-8")

    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(cfg)
    result = adapters["gaia_dr4"].query(
        CandidatePosition(150.113245, 2.214831, PositionCovariance(0.0025, 0.0002, 0.0021), 61021.375),
        1.5,
        61021.375,
        QueryConstraints(filters=(), candidate_id=CONFIRMED_ID),
    )
    assert result.coverage_state is CoverageState.MATCHED
    assert result.matches == ()


def test_mpc_aperture_formula(config):
    adapters = build_adapters(config)
    mpc = adapters["mpc"]
    # sig_ast = sqrt((var_ra + var_dec)/2); radius = clip(5*sqrt(sig_ast^2 + sig_eph^2), 5, 300)
    cand = CandidatePosition(
        ra_deg=0.0, dec_deg=0.0, covariance=PositionCovariance(0.0025, 0.0, 0.0021), epoch_mjd_tdb=60000.0
    )
    from crossmatch.adapter_protocol import QueryConstraints

    radius = mpc.search_radius_arcsec(cand, QueryConstraints(filters=(), candidate_id="x"))
    sig_ast = math_sqrt((0.0025 + 0.0021) / 2.0)
    expected = max(5.0, min(300.0, 5.0 * math_sqrt(sig_ast * sig_ast + 1.0 * 1.0)))
    assert radius == pytest.approx(expected, rel=1e-12)

    # Tiny covariance: the ephemeris sigma dominates, radius sits just above
    # the 5" floor (5 * sqrt(1e-8 + 1) = 5.000000025").
    tiny = CandidatePosition(
        ra_deg=0.0, dec_deg=0.0, covariance=PositionCovariance(1e-8, 0.0, 1e-8), epoch_mjd_tdb=60000.0
    )
    assert mpc.search_radius_arcsec(tiny, QueryConstraints(filters=(), candidate_id="x")) == pytest.approx(
        5.0 * math.sqrt(1e-8 + 1.0), rel=1e-12
    )

    # Huge covariance caps at 300".
    huge = CandidatePosition(
        ra_deg=0.0, dec_deg=0.0, covariance=PositionCovariance(1e6, 0.0, 1e6), epoch_mjd_tdb=60000.0
    )
    assert mpc.search_radius_arcsec(huge, QueryConstraints(filters=(), candidate_id="x")) == pytest.approx(300.0, rel=1e-9)


def math_sqrt(x):
    import math

    return math.sqrt(x)


def test_mover_fixture_mpc_match_parses(config):
    from crossmatch.adapter_protocol import QueryConstraints

    adapters = build_adapters(config)
    result = adapters["mpc"].query(
        CandidatePosition(187.23456, 8.91011, PositionCovariance(0.0025, 0.0002, 0.0021), 61028.25),
        5.0,
        61028.25,
        QueryConstraints(filters=(), candidate_id=MOVER_ID),
    )
    assert result.coverage_state is CoverageState.MATCHED
    assert len(result.matches) == 1
    match = result.matches[0]
    assert match.catalog_object_id == "2026 XY53"
    assert match.ref_epoch is None  # ephemeris positions are epoch-of-date
    assert match.extra.get("ephemeris", {}).get("rate_total_mas_yr") == 120.0