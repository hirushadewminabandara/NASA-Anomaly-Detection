"""Epoch-propagation tests (parent 3.7): tangent plane, 3D fallback, missing-PM
inflation, as-is records, and the 3D trigger thresholds."""

from __future__ import annotations

import math

import pytest

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    Morphology,
    PositionCovariance,
)
from crossmatch.epoch import (
    EpochConfig,
    offset_to_absolute,
    propagate_3d,
    propagate_to_epoch,
    propagate_tangent_plane,
    ref_epoch_to_mjd,
    should_use_3d,
)

CFG = EpochConfig()
J2000_MJD = 51544.5
JULIAN_YEAR = 365.25
REF_MJD_DR4 = J2000_MJD + 17.5 * JULIAN_YEAR  # 57936.375


def make_candidate(ra=150.0, dec=2.0, epoch=60000.0, cov=(0.0025, 0.0002, 0.0021)):
    return CandidatePosition(
        ra_deg=ra,
        dec_deg=dec,
        covariance=PositionCovariance(*cov),
        epoch_mjd_tdb=epoch,
    )


def make_match(
    ra=150.0,
    dec=2.0,
    cov=(0.0009, 0.0001, 0.0008),
    ref=2017.5,
    pmra=10.0,
    pmdec=0.0,
    pmra_err=0.03,
    pmdec_err=0.04,
    parallax=None,
    parallax_err=None,
    rv=None,
    rv_err=None,
):
    return CatalogMatch(
        catalog_object_id="test-source",
        ra_deg=ra,
        dec_deg=dec,
        position_covariance=PositionCovariance(*cov),
        morphology=Morphology.POINT,
        ref_epoch=ref,
        pmra_mas_yr=pmra,
        pmdec_mas_yr=pmdec,
        pmra_err_mas_yr=pmra_err,
        pmdec_err_mas_yr=pmdec_err,
        parallax_mas=parallax,
        parallax_err_mas=parallax_err,
        radial_velocity_kms=rv,
        radial_velocity_err_kms=rv_err,
    )


def test_ref_epoch_conversion():
    # Gaia DR4 J2017.5 -> MJD 57936.375 (2017 July), not 57936.0 or similar.
    assert ref_epoch_to_mjd(2017.5, CFG) == pytest.approx(57936.375, abs=1e-9)
    assert ref_epoch_to_mjd(2016.0, CFG) == pytest.approx(J2000_MJD + 16.0 * JULIAN_YEAR, abs=1e-9)


def test_no_ref_epoch_is_as_is():
    match = make_match(ref=None)
    cand = make_candidate()
    result = propagate_to_epoch(match, cand, 60000.0, CFG)
    assert result.method == "as_is"
    assert result.pm_applied is False
    assert result.ra_deg == match.ra_deg
    assert result.dec_deg == match.dec_deg
    assert result.covariance == match.position_covariance
    assert result.original_epoch_mjd is None


def test_tangent_plane_propagation_moves_by_proper_motion():
    cand = make_candidate()
    match = make_match(pmra=10.0, pmdec=0.0)
    target = REF_MJD_DR4 + 2.0 * JULIAN_YEAR  # dt = 2 yr exactly
    result = propagate_to_epoch(match, cand, target, CFG)
    assert result.method == "tangent_plane"
    assert result.pm_applied is True
    assert result.baseline_years == pytest.approx(2.0, abs=1e-9)
    # Match sits exactly on the candidate: xi0 = eta0 = 0, so after 2 yr the
    # offset is (10 mas/yr * 2 yr) / 1000 = 0.02" in xi, 0 in eta.
    exp_ra, exp_dec = offset_to_absolute(cand, 0.02, 0.0)
    assert result.ra_deg == pytest.approx(exp_ra, rel=1e-9)
    assert result.dec_deg == pytest.approx(exp_dec, rel=1e-9)
    # Covariance: catalog variance + PM transport terms per axis
    # ((pm_err_mas/1000 * dt)^2 in arcsec^2); cov_ra_dec transports unchanged.
    expected_var_ra = 0.0009 + (0.03 * 2.0 / 1000.0) ** 2
    expected_var_dec = 0.0008 + (0.04 * 2.0 / 1000.0) ** 2
    assert result.covariance.var_ra_arcsec2 == pytest.approx(expected_var_ra, rel=1e-9)
    assert result.covariance.var_dec_arcsec2 == pytest.approx(expected_var_dec, rel=1e-9)
    assert result.covariance.cov_ra_dec_arcsec2 == pytest.approx(0.0001, rel=1e-12)


def test_missing_proper_motion_holds_position_and_inflates():
    cand = make_candidate()
    match = make_match(pmra=None, pmdec=None, pmra_err=None, pmdec_err=None)
    target = REF_MJD_DR4 + 5.0 * JULIAN_YEAR
    result = propagate_to_epoch(match, cand, target, CFG)
    assert result.method == "stationary_inflated"
    assert result.pm_applied is False
    # Position held at the catalog epoch (match == candidate position here).
    assert result.ra_deg == pytest.approx(match.ra_deg, rel=1e-12)
    assert result.dec_deg == pytest.approx(match.dec_deg, rel=1e-12)
    # Both variances inflated by missing_pm_uncertainty^2 = 0.1^2 = 0.01.
    assert result.covariance.var_ra_arcsec2 == pytest.approx(0.0009 + 0.01, rel=1e-12)
    assert result.covariance.var_dec_arcsec2 == pytest.approx(0.0008 + 0.01, rel=1e-12)


def test_should_use_3d_triggers():
    clean = make_match(pmra=10.0, pmdec=0.0)
    use, reason = should_use_3d(clean, 2.0, CFG)
    assert use is False
    assert reason == ""

    # Baseline beyond the provisional threshold.
    long_baseline = make_match(pmra=1.0)
    use, reason = should_use_3d(long_baseline, 10.5, CFG)
    assert use is True and "baseline" in reason

    # Near-polar position.
    polar = make_match(dec=85.0, pmra=1.0)
    use, reason = should_use_3d(polar, 2.0, CFG)
    assert use is True and "|dec|" in reason

    # Significant parallax: 5 mas at 50 sigma.
    parallax_sig = make_match(parallax=5.0, parallax_err=0.1, pmra=1.0)
    use, reason = should_use_3d(parallax_sig, 2.0, CFG)
    assert use is True and "parallax" in reason

    # Parallax below the significance floor does not trigger.
    parallax_noise = make_match(parallax=5.0, parallax_err=1.0, pmra=1.0)  # 5 sigma
    use, _ = should_use_3d(parallax_noise, 2.0, CFG)
    assert use is False

    # Proper-motion shift beyond the tangent-plane bound (3600" = 1 deg).
    # 2e9 mas/yr = 2000 arcsec/yr; over 2 yr the shift is 4000" > 3600".
    fast = make_match(pmra=2.0e9, pmdec=0.0)
    use, reason = should_use_3d(fast, 2.0, CFG)
    assert use is True and "pm shift" in reason
    # A normal star PM (10 mas/yr) never trips the shift guard.
    normal = make_match(pmra=10.0, pmdec=0.0)
    use, _ = should_use_3d(normal, 2.0, CFG)
    assert use is False


def test_3d_propagation_method_and_covariance():
    cand = make_candidate()
    match = make_match(
        pmra=5.0,
        pmdec=0.0,
        parallax=2.0,
        parallax_err=0.05,
        rv=10.0,
        rv_err=1.0,
    )
    target = REF_MJD_DR4 + 5.0 * JULIAN_YEAR
    result = propagate_to_epoch(match, cand, target, CFG)
    assert result.method == "space_motion_3d"
    assert result.pm_applied is True
    assert result.degraded is False
    assert math.isfinite(result.ra_deg) and math.isfinite(result.dec_deg)
    assert result.covariance.var_ra_arcsec2 > 0.0
    assert result.covariance.var_dec_arcsec2 > 0.0
    # Original catalog position and epoch are preserved for the audit trail.
    assert result.original_ra_deg == match.ra_deg
    assert result.original_dec_deg == match.dec_deg
    assert result.original_epoch_mjd == pytest.approx(REF_MJD_DR4, abs=1e-9)


def test_3d_without_distance_degrades_to_tangent_plane():
    # Baseline triggers 3D (17.5 yr > 10) but the record has no parallax/RV,
    # so the exact state cannot be built: degraded tangent plane.
    cand = make_candidate(epoch=60000.0)
    match = make_match(ref=2005.0, pmra=50.0, pmdec=0.0)
    result = propagate_to_epoch(match, cand, 60000.0, CFG)
    assert result.method == "tangent_plane_degraded"
    assert result.degraded is True
    assert result.pm_applied is True
    assert result.baseline_years == pytest.approx(
        (60000.0 - (J2000_MJD + 5.0 * JULIAN_YEAR)) / JULIAN_YEAR, abs=1e-9
    )


def test_propagate_3d_returns_none_without_state():
    cand = make_candidate()
    match = make_match(parallax=None, rv=None)
    assert propagate_3d(match, cand, 60000.0, CFG) is None


def test_tangent_plane_direct_call_matches_dispatch():
    cand = make_candidate()
    match = make_match()
    target = REF_MJD_DR4 + 2.0 * JULIAN_YEAR
    direct = propagate_tangent_plane(match, cand, target, CFG)
    dispatched = propagate_to_epoch(match, cand, target, CFG)
    assert direct.ra_deg == pytest.approx(dispatched.ra_deg, rel=1e-12)
    assert direct.method == dispatched.method