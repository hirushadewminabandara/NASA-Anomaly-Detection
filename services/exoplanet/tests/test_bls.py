"""BLS tests (parent §3.8 item 2, R2).

Covers: injection-recovery within the DOCUMENTED tolerances (period 0.15%,
epoch 10 min, duration 15%, depth 30% - the depth tolerance reflects the
structural flatten running-median pull-down + box-fit discretization recorded
in TODO.md), the initial gates (SDE >= 7.0, depth_snr >= 8, >= 3 transits,
quality concentration), dip-only ranking (a brightening box is never a
transit candidate), and periodogram/mask outputs.
"""

from __future__ import annotations

import numpy as np
import pytest

from exoplanet.bls import bls_search, in_transit_mask
from exoplanet.models import LightCurve
from exoplanet.preprocessing import preprocess


@pytest.fixture(scope="session")
def transit_pp(config, transit_lc):
    return preprocess(transit_lc, config.preprocessing,
                      max_trial_duration_days=config.bls.duration_max_days,
                      remove_outliers=False)


@pytest.fixture(scope="session")
def transit_bls(config, transit_pp):
    return bls_search(transit_pp, config.bls)


# ------------------------------------------------------- injection recovery
def test_injected_transit_recovery_within_documented_tolerances(
    config, transit_bls, transit_ground_truth
):
    gt = transit_ground_truth
    b = transit_bls
    # period: documented tolerance 0.15% (measured ~0.07%)
    assert abs(b.period_days - gt["period_days"]) / gt["period_days"] <= 0.0015
    # epoch: documented tolerance 10 min (measured ~5 min)
    assert abs(b.epoch_bjd_tdb - gt["epoch_bjd_tdb"]) * 24.0 * 60.0 <= 10.0
    # duration: documented tolerance 15% (measured ~0.03%)
    assert abs(b.duration_hours - gt["duration_hours"]) / gt["duration_hours"] <= 0.15
    # depth: documented tolerance 30% (measured ~21%; structural flatten bias,
    # TODO.md - BLS box depth is the detection statistic, not the final depth)
    assert abs(b.depth_ppm - gt["depth_ppm"]) / gt["depth_ppm"] <= 0.30
    # transit count exact
    assert b.transit_count == gt["n_transits"]


def test_initial_gates_pass_on_injected_transit(config, transit_bls):
    b = transit_bls
    assert b.passed_gates is True
    gd = b.gate_detail
    assert gd["sde"] is True and gd["sde_value"] >= config.bls.sde_min
    assert gd["depth_snr"] is True and gd["depth_snr_value"] >= config.bls.depth_snr_min
    assert gd["transits"] is True and gd["transit_count"] >= config.bls.min_transits
    assert gd["quality"] is True
    assert gd["quality_concentration"] <= config.bls.quality_concentration_max


def test_error_estimates_populated(transit_bls):
    b = transit_bls
    assert b.period_error_days is not None and b.period_error_days > 0
    assert b.epoch_error_days is not None and b.epoch_error_days > 0
    assert b.depth_error_ppm is not None and b.depth_error_ppm > 0
    assert b.duration_error_hours is not None and b.duration_error_hours > 0


# ------------------------------------------------------------- dip-only rule
def test_brightening_box_is_never_a_transit_candidate(config):
    """Regression (Tract 5): power = depth^2 once ranked noise BRIGHTENINGS
    above dips. Transit search fits dips only (depth = out_mean - in_mean > 0).
    A pure periodic bump must not yield a deep 'detection'."""
    rng = np.random.default_rng(5)
    n, cadence_s = 3000, 300.0
    time = 2459000.0 + np.arange(n) * (cadence_s / 86400.0)
    bump = in_transit_mask(time, 2459000.4, 3.0, 0.2)
    flux = 1.0 + bump * 0.02 + rng.normal(0.0, 200e-6, n)  # 2% BRIGHTENING boxes
    lc = LightCurve(time=time, flux=flux, flux_err=np.full(n, 200e-6),
                    target_id="TIC-BUMP", mission="TESS", cadence_seconds=cadence_s)
    b = bls_search(lc, config.bls)
    assert b.depth_ppm >= 0.0  # never negative
    assert b.depth_ppm < 5000.0  # the 20000-ppm bump was NOT fit as a dip
    assert b.bls_depth_snr >= 0.0


# ---------------------------------------------------------------- gate fires
def test_flat_baseline_fails_transit_gate(config, load_fixture_lc):
    # run the detection pass exactly as the pipeline does (flatten only)
    lc = load_fixture_lc("flat_baseline")
    pp = preprocess(lc, config.preprocessing,
                    max_trial_duration_days=config.bls.duration_max_days,
                    remove_outliers=False)
    b = bls_search(pp, config.bls)
    assert b.passed_gates is False
    assert b.gate_detail["transits"] is False  # spurious noise fit, < 3 transits


def test_quality_concentration_gate_fails(config):
    rng = np.random.default_rng(9)
    n, cadence_s = 2400, 300.0
    time = 2459000.0 + np.arange(n) * (cadence_s / 86400.0)
    dip = in_transit_mask(time, 2459000.4, 1.7, 0.12)
    flux = 1.0 - dip * 0.015 + rng.normal(0.0, 300e-6, n)
    quality = np.zeros(n, dtype=int)
    quality[dip] = 8  # every in-transit point carries a flag -> 100% > 50%
    lc = LightCurve(time=time, flux=flux, flux_err=np.full(n, 300e-6),
                    quality=quality, target_id="TIC-Q", mission="TESS",
                    cadence_seconds=cadence_s)
    b = bls_search(lc, config.bls)
    assert b.gate_detail["quality"] is False
    assert b.gate_detail["quality_concentration"] > config.bls.quality_concentration_max
    assert b.passed_gates is False


def test_too_few_points_is_safe(config):
    lc = LightCurve(time=np.arange(5.0), flux=np.ones(5), flux_err=np.full(5, 1e-3))
    b = bls_search(lc, config.bls)
    assert b.passed_gates is False
    assert b.gate_detail.get("reason") == "too_few_points"


# ------------------------------------------------------- synthetic recovery
def test_small_synthetic_recovery(config):
    """Independent of the committed fixtures: clean 5-transit synthetic at
    period 1.7 d recovers within tight tolerances."""
    rng = np.random.default_rng(31)
    n, cadence_s = 2400, 300.0
    period, epoch, dur = 1.7, 2459000.4, 0.12
    time = 2459000.0 + np.arange(n) * (cadence_s / 86400.0)
    dip = in_transit_mask(time, epoch, period, dur)
    flux = 1.0 - dip * 0.015 + rng.normal(0.0, 300e-6, n)
    lc = LightCurve(time=time, flux=flux, flux_err=np.full(n, 300e-6),
                    target_id="TIC-SYNTH", mission="TESS", cadence_seconds=cadence_s)
    b = bls_search(lc, config.bls)
    assert b.passed_gates is True
    assert abs(b.period_days - period) / period <= 0.005
    assert abs(b.epoch_bjd_tdb - epoch) * 24.0 * 60.0 <= 15.0
    assert abs(b.duration_hours - dur * 24.0) / (dur * 24.0) <= 0.25
    assert abs(b.depth_ppm - 15000.0) / 15000.0 <= 0.25


# ------------------------------------------------------ periodogram + mask
def test_periodogram_output_shape_and_peak(config, transit_bls):
    b = transit_bls
    assert b.periodogram is not None and b.period_grid is not None
    assert b.periodogram.size == b.period_grid.size
    assert b.periodogram.size > 10
    assert np.all(np.isfinite(b.periodogram)) and np.all(b.periodogram >= 0.0)
    peak_period = float(b.period_grid[int(np.argmax(b.periodogram))])
    # coarse-grid peak near the refined solution (grid resolution ~1.3%)
    assert abs(peak_period - b.period_days) / b.period_days <= 0.03


def test_in_transit_mask_geometry(config, transit_pp, transit_bls):
    b = transit_bls
    mask = b.in_transit_mask
    assert mask is not None and mask.any()
    assert mask.size == int(np.asarray(transit_pp.time).size)
    time = np.asarray(transit_pp.time, dtype=float)
    ph = (time - b.epoch_bjd_tdb) / b.period_days
    ph = ph - np.floor(ph + 0.5)  # cycles from a transit centre, [-0.5, 0.5)
    half_width = (b.duration_hours / 24.0 / 2.0) / b.period_days
    assert np.all(np.abs(ph[mask]) <= half_width + 1e-12)
    # masked count consistent with transit_count x duration x cadence
    expected = b.transit_count * (b.duration_hours / 24.0) / (
        transit_pp.cadence_seconds / 86400.0
    )
    assert abs(float(mask.sum()) - expected) / expected <= 0.15