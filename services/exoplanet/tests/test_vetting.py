"""Vetting tests (parent §3.8 items 4-6, R4).

Synthetic, noise-free (or controlled-noise) light curves with known ephemerides
so every statistic has an exactly known expected value: odd/even depth
significance (Z_oe bands 3/5), secondary-eclipse significance (> 5 rejects),
V-shape inner/outer depth ratio, centroid-shift significance with
CENTROID_UNAVAILABLE containment (a missing series is never a pass), Gaia
60-arcsec contamination, variability ratio, and the hard-gate combination.
"""

from __future__ import annotations

import numpy as np
import pytest

from exoplanet.bls import in_transit_mask
from exoplanet.models import BLSResult, CentroidStats, PreprocessedLightCurve, VettingMetrics
from exoplanet.vetting import (
    centroid_shift,
    contamination,
    hard_gates,
    run_vetting,
    variability_ratio,
)

CADENCE_DAYS = 86400.0
FLUX_ERR = 300e-6


def _build(
    period=2.0,
    epoch=2459000.3,
    dur_d=0.12,
    n=1440,
    cadence_s=300.0,
    depth_ppm=10000.0,
    depth_fn=None,
    ramp=False,
    secondary_ppm=0.0,
    noise_ppm=0.0,
    seed=1,
):
    """Synthetic (pp, bls) pair with transits at epoch + k*period."""
    rng = np.random.default_rng(seed)
    time = 2459000.0 + np.arange(n) * (cadence_s / CADENCE_DAYS)
    flux = 1.0 + (rng.normal(0.0, noise_ppm / 1e6, n) if noise_ppm > 0 else 0.0)
    ks = np.round((time - epoch) / period).astype(int)
    centers = epoch + ks * period
    in_tr = np.abs(time - centers) <= dur_d / 2.0
    depths = (
        np.array([float(depth_fn(int(k))) for k in ks])
        if depth_fn is not None
        else np.full(n, float(depth_ppm))
    )
    if ramp:
        u = np.abs(time - centers) / dur_d  # [0, 0.5] inside the mask
        point_depth = depths * np.clip(1.0 - 2.0 * u, 0.0, None)
    else:
        point_depth = depths
    flux = flux - np.where(in_tr, point_depth / 1e6, 0.0)
    if secondary_ppm > 0:
        sec_centers = epoch + period / 2.0 + ks * period
        in_sec = np.abs(time - sec_centers) <= dur_d / 2.0
        flux = flux - np.where(in_sec, secondary_ppm / 1e6, 0.0)
    mask = in_transit_mask(time, epoch, period, dur_d)
    avg_depth = float(np.mean(depths[in_tr])) if np.any(in_tr) else float(depth_ppm)
    pp = PreprocessedLightCurve(
        time=time,
        flux=flux,
        flux_err=np.full(n, FLUX_ERR),
        quality=np.zeros(n, dtype=int),
        timecorr=np.zeros(n),
        cadence_seconds=cadence_s,
    )
    bls = BLSResult(
        period_days=period,
        epoch_bjd_tdb=epoch,
        depth_ppm=avg_depth,
        duration_hours=dur_d * 24.0,
        transit_count=int(len(np.unique(ks[in_tr]))) if np.any(in_tr) else 0,
        bls_depth_snr=50.0,
        bls_sde=20.0,
        in_transit_mask=mask,
        passed_gates=True,
        gate_detail={"sde": True, "depth_snr": True, "transits": True, "quality": True},
    )
    return pp, bls


# ------------------------------------------------------- odd/even (item 4)
def test_symmetric_transits_low_zoe(config):
    pp, bls = _build(depth_ppm=10000.0)
    m = run_vetting(pp, bls, config.vetting)
    assert m.odd_even_significance is not None
    assert m.odd_even_significance < config.vetting.odd_even_pass  # < 3


def test_alternating_depths_high_zoe(config):
    pp, bls = _build(depth_fn=lambda k: 20000.0 if k % 2 == 0 else 10000.0)
    m = run_vetting(pp, bls, config.vetting)
    assert m.odd_even_significance is not None
    assert m.odd_even_significance > config.vetting.odd_even_review  # > 5 rejects
    assert m.odd_even_depth_difference_ppm == pytest.approx(10000.0, rel=0.05)


def test_single_transit_zoe_is_none(config):
    pp, bls = _build(period=2.0, n=350)  # baseline 1.22 d -> one transit
    m = run_vetting(pp, bls, config.vetting)
    assert m.odd_even_significance is None
    assert m.odd_even_depth_difference_ppm is None


# ------------------------------------------------- secondary eclipse (item 4)
def test_secondary_eclipse_detected(config):
    pp, bls = _build(depth_ppm=10000.0, secondary_ppm=10000.0)
    m = run_vetting(pp, bls, config.vetting)
    assert m.secondary_eclipse_significance is not None
    assert m.secondary_eclipse_significance > config.vetting.secondary_eclipse_reject


def test_no_secondary_low_significance(config):
    pp, bls = _build(depth_ppm=10000.0, secondary_ppm=0.0)
    m = run_vetting(pp, bls, config.vetting)
    assert m.secondary_eclipse_significance is None or (
        m.secondary_eclipse_significance <= config.vetting.secondary_eclipse_reject
    )


# ------------------------------------------------------------- V-shape (item 4)
def test_box_transit_not_vshaped(config):
    pp, bls = _build(depth_ppm=10000.0)
    m = run_vetting(pp, bls, config.vetting)
    assert m.vshape_flag is False
    assert m.vshape_slope == pytest.approx(1.0, abs=0.05)


def test_ramp_transit_flagged_vshaped(config):
    pp, bls = _build(depth_ppm=10000.0, ramp=True)
    m = run_vetting(pp, bls, config.vetting)
    assert m.vshape_flag is True
    assert m.vshape_slope is not None and m.vshape_slope > 1.5  # inner/outer ratio


# ---------------------------------------------------------- centroid (item 5)
def test_centroid_unavailable_is_never_a_pass(config):
    pp, bls = _build()
    c = centroid_shift(None, bls, config.vetting)
    assert c.available is False
    assert c.reason == "CENTROID_UNAVAILABLE"
    m = run_vetting(pp, bls, config.vetting, centroid_series=None)
    assert m.centroid is not None and m.centroid.available is False
    passed, detail = hard_gates(m, bls, config.vetting)
    assert passed is False
    assert detail["centroid"] is False


def test_centroid_on_target_low_z(config):
    pp, bls = _build()
    rng = np.random.default_rng(77)
    n = len(pp.time)
    col = 500.0 + rng.normal(0.0, 0.01, n)
    row = 500.0 + rng.normal(0.0, 0.01, n)
    c = centroid_shift((col, row), bls, config.vetting)
    assert c.available is True
    assert c.z_centroid is not None
    assert c.z_centroid < config.vetting.centroid_pass  # < 3


def test_centroid_offset_high_z(config):
    pp, bls = _build()
    rng = np.random.default_rng(78)
    n = len(pp.time)
    mask = bls.in_transit_mask
    col = 500.0 + rng.normal(0.0, 0.01, n)
    row = 500.0 + rng.normal(0.0, 0.01, n)
    col[mask] += 0.5  # in-transit photocenter shifted half a pixel
    c = centroid_shift((col, row), bls, config.vetting)
    assert c.available is True
    assert c.z_centroid is not None
    assert c.z_centroid > config.vetting.centroid_ambiguous  # > 5 -> background EB


# ------------------------------------------------------- contamination (item 6)
def test_contamination_none_is_none(config):
    _, bls = _build()
    ratio, feasible, dilution = contamination(None, bls, config.vetting)
    assert ratio is None and feasible is None and dilution is None


def test_contamination_within_gaia_radius(config):
    _, bls = _build(depth_ppm=10000.0)
    hood = [
        {"sep_arcsec": 30.0, "flux": 0.3},   # inside 60"
        {"sep_arcsec": 90.0, "flux": 5.0},   # outside - ignored
    ]
    ratio, feasible, dilution = contamination(hood, bls, config.vetting)
    assert ratio == pytest.approx(0.3 / 1.3, abs=1e-4)
    assert feasible is False  # below the 0.5 flag
    assert dilution == pytest.approx(10000.0 / (1.0 - 0.3 / 1.3), rel=1e-3)


def test_contamination_flagged_when_dominant(config):
    _, bls = _build(depth_ppm=10000.0)
    hood = [{"sep_arcsec": 10.0, "flux": 2.0}]
    ratio, feasible, dilution = contamination(hood, bls, config.vetting)
    assert ratio == pytest.approx(2.0 / 3.0, abs=1e-4)
    assert feasible is True
    assert dilution is not None and dilution > 10000.0


# ---------------------------------------------------- variability (item 7 input)
def test_variability_ratio_tracks_scatter_over_depth(config):
    pp, bls = _build(depth_ppm=1000.0, noise_ppm=2000.0, seed=5)
    ratio, scatter = variability_ratio(pp.time, pp.flux, bls)
    assert ratio is not None and scatter is not None
    assert scatter == pytest.approx(2000.0, rel=0.25)
    assert ratio == pytest.approx(2.0, abs=0.5)


# ------------------------------------------------------------- hard gates (R4)
def _metrics(z_oe=1.0, sec=0.5, ratio=0.5, centroid=None, contam=None):
    return VettingMetrics(
        odd_even_depth_difference_ppm=100.0,
        odd_even_significance=z_oe,
        secondary_eclipse_significance=sec,
        vshape_flag=False,
        vshape_slope=1.0,
        centroid=centroid if centroid is not None else CentroidStats(z_centroid=0.5, available=True),
        contamination_ratio=contam,
        variability_ratio=ratio,
        out_of_transit_scatter_ppm=500.0,
    )


def test_hard_gates_all_clean_pass(config):
    _, bls = _build()
    passed, detail = hard_gates(_metrics(), bls, config.vetting)
    assert passed is True
    assert all(detail[k] for k in ("bls", "odd_even", "secondary_eclipse", "centroid", "contamination"))


def test_hard_gates_fail_on_zoe_review_band(config):
    _, bls = _build()
    passed, detail = hard_gates(_metrics(z_oe=4.0), bls, config.vetting)
    assert passed is False
    assert detail["odd_even"] is False


def test_hard_gates_fail_on_contamination(config):
    _, bls = _build()
    passed, detail = hard_gates(_metrics(contam=0.7), bls, config.vetting)
    assert passed is False
    assert detail["contamination"] is False


def test_hard_gates_fail_without_bls_detection(config):
    _, bls = _build()
    bls_nogates = BLSResult(
        period_days=bls.period_days, epoch_bjd_tdb=bls.epoch_bjd_tdb,
        depth_ppm=bls.depth_ppm, duration_hours=bls.duration_hours,
        transit_count=bls.transit_count, bls_depth_snr=bls.bls_depth_snr,
        bls_sde=bls.bls_sde, in_transit_mask=bls.in_transit_mask,
        passed_gates=False, gate_detail={"sde": False, "depth_snr": False,
                                         "transits": False, "quality": True},
    )
    passed, detail = hard_gates(_metrics(), bls_nogates, config.vetting)
    assert passed is False
    assert detail["bls"] is False