"""Preprocessing tests (parent §3.8 item 1, R1).

Covers: raw-column retention (never zero-filled), per-sector normalization,
flatten window >= 5x max trial duration, outlier removal ONLY outside candidate
transit masks (the two-pass regression that protects deep eclipses), sector
stitching that retains offsets, and the replayable record (D3).
"""

from __future__ import annotations

import numpy as np
import pytest

from exoplanet.bls import in_transit_mask
from exoplanet.models import LightCurve
from exoplanet.preprocessing import (
    flatten_window_samples,
    outlier_mask,
    preprocess,
    stitch_sectors,
)

CADENCE_DAYS = 86400.0


def _synthetic_lc(
    n: int = 2000,
    cadence_s: float = 120.0,
    seed: int = 7,
    noise_ppm: float = 500.0,
    dip_ppm: float = 0.0,
    period_d: float | None = None,
    epoch: float = 2459000.3,
    dur_d: float = 0.12,
    quality_value: int = 0,
) -> LightCurve:
    rng = np.random.default_rng(seed)
    time = 2459000.0 + np.arange(n) * (cadence_s / CADENCE_DAYS)
    flux = 1.0 + rng.normal(0.0, noise_ppm / 1e6, n)
    if dip_ppm > 0.0 and period_d is not None:
        m = in_transit_mask(time, epoch, period_d, dur_d)
        flux = flux - m * (dip_ppm / 1e6)
    quality = np.full(n, quality_value, dtype=int)
    return LightCurve(
        time=time,
        flux=flux,
        flux_err=np.full(n, noise_ppm / 1e6),
        timecorr=np.zeros(n),
        quality=quality,
        target_id="TIC-PRE-TEST",
        mission="TESS",
        sector=1,
        cadence_seconds=cadence_s,
    )


# ---------------------------------------------------------------- window size
def test_flatten_window_samples_respects_min_factor():
    # §3.8 item 1: window >= 5x the maximum trial duration, in samples.
    max_dur = 0.30
    cadence_s = 120.0
    window = flatten_window_samples(max_dur, cadence_s, 5)
    assert window * (cadence_s / CADENCE_DAYS) >= 5.0 * max_dur - 1e-9
    assert window == int(np.ceil(5.0 * max_dur / (cadence_s / CADENCE_DAYS)))


def test_preprocess_flatten_window_is_odd_and_geq_minimum(config):
    lc = _synthetic_lc(n=1500)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    remove_outliers=False)
    minimum = flatten_window_samples(0.30, lc.cadence_seconds,
                                     config.preprocessing.flatten_window_min_factor)
    assert pp.flatten_window_samples % 2 == 1  # forced odd for a centered window
    assert pp.flatten_window_samples >= minimum


# ------------------------------------------------------- raw retention (R1/§4.1)
def test_preprocess_retains_raw_columns_and_indices(config):
    lc = _synthetic_lc(n=1200, quality_value=0)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    remove_outliers=False)
    assert pp.quality is not None and pp.timecorr is not None
    assert pp.raw_flux is not None and pp.kept_indices is not None
    assert len(pp.time) == len(pp.kept_indices) == len(pp.raw_flux)
    # exact equality (boolean-mask selection); np.allclose's default rtol on
    # BJD timestamps (~24.6 days at 1e-5) would make this vacuous
    assert np.array_equal(pp.time, lc.time[pp.kept_indices])
    assert np.array_equal(pp.raw_flux, lc.flux[pp.kept_indices])
    # raw retention: raw_flux_err holds the un-transformed error; flux_err is
    # normalized to flux units by preprocess (err-scale fix, TIC 261136679 run)
    assert np.array_equal(pp.raw_flux_err, lc.flux_err[pp.kept_indices])
    # metadata carried through
    assert pp.target_id == lc.target_id and pp.mission == lc.mission
    assert pp.sector == lc.sector and pp.cadence_seconds == lc.cadence_seconds


def test_remove_outliers_false_keeps_every_point(config):
    lc = _synthetic_lc(n=1000, dip_ppm=20000.0, period_d=2.5)  # 40-sigma dips
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    remove_outliers=False)
    assert pp.outliers_removed == 0
    assert len(pp.time) == 1000


# ------------------------------------------- outlier removal vs transit masks
def test_outlier_removal_without_mask_clips_deep_dips(config):
    """Regression: single-pass clipping destroys a deep eclipse before any
    transit mask exists (the Tract 5 EB bug). Without a mask, 40-sigma dip
    points ARE flagged; the pipeline therefore runs detection with
    remove_outliers=False first."""
    lc = _synthetic_lc(n=4000, cadence_s=120.0, noise_ppm=500.0,
                       dip_ppm=20000.0, period_d=2.5, dur_d=0.15)
    pp_noclip = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                           remove_outliers=False)
    pp_clip = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                         transit_mask=None)
    assert pp_noclip.outliers_removed == 0
    assert pp_clip.outliers_removed >= 50  # the dip points got clipped
    dip_t = 2459000.3
    # absolute window (np.isclose's default rtol is vacuous on BJD timestamps)
    assert not np.any(np.abs(pp_clip.time - dip_t) <= 0.01)


def test_outlier_removal_with_mask_protects_transits(config):
    lc = _synthetic_lc(n=4000, cadence_s=120.0, noise_ppm=500.0,
                       dip_ppm=20000.0, period_d=2.5, dur_d=0.15)
    mask = in_transit_mask(lc.time, 2459000.3, 2.5, 0.15)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    transit_mask=mask)
    # dip points survive; only rare noise outliers may go
    assert pp.outliers_removed <= 10
    dip_t = 2459000.3
    sel = np.abs(pp.time - dip_t) <= 0.01  # absolute window (rtol vacuous on BJD)
    assert np.any(sel)
    # and the surviving dip is still deep (signal preserved, §3.8 item 1)
    assert float(np.min(pp.flux[sel])) < 0.99  # >= 1% below baseline


def test_outlier_mask_flags_only_extreme_spikes():
    rng = np.random.default_rng(11)
    flux = 1.0 + rng.normal(0.0, 0.001, 1000)
    spike_idx = np.array([100, 500, 900])
    flux[spike_idx] = 1.05  # 50 sigma
    flagged = outlier_mask(flux, sigma=5.0)
    assert set(np.flatnonzero(flagged).tolist()) >= set(spike_idx.tolist())
    assert int(flagged.sum()) <= 10


# ------------------------------------------------------------- normalization
def test_normalization_centers_flux_and_retains_offset(config):
    lc = _synthetic_lc(n=1500, noise_ppm=300.0)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    remove_outliers=False)
    assert abs(float(np.median(pp.flux)) - 1.0) < 0.01
    assert len(pp.sector_offsets) == 1
    assert abs(pp.sector_offsets[0] - float(np.median(lc.flux))) < 1e-12


def test_flatten_preserves_box_transit_shape(config):
    lc = _synthetic_lc(n=1728, cadence_s=600.0, noise_ppm=300.0,
                       dip_ppm=10000.0, period_d=2.0, dur_d=0.12)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30,
                    remove_outliers=False)
    mask = in_transit_mask(pp.time, 2459000.3, 2.0, 0.12)
    depth = float(np.median(pp.flux[~mask])) - float(np.median(pp.flux[mask]))
    # flatten (window 216 samples, transit ~8% of window) must keep >= 50%
    assert depth >= 0.005, f"transit depth collapsed to {depth}"


# ------------------------------------------------------------------ stitching
def _sector_lc(median_flux: float, t0: float, n: int = 500, seed: int = 3) -> LightCurve:
    rng = np.random.default_rng(seed)
    time = t0 + np.arange(n) * (120.0 / CADENCE_DAYS)
    flux = median_flux + rng.normal(0.0, 0.0003, n)
    return LightCurve(time=time, flux=flux, flux_err=np.full(n, 0.0003),
                      target_id="TIC-STITCH", mission="TESS", sector=int(t0) % 100,
                      cadence_seconds=120.0)


def test_stitch_sectors_retains_offsets():
    a = _sector_lc(1.00, 2459000.0, seed=3)
    b = _sector_lc(1.05, 2459002.0, seed=4)
    stitched, offsets = stitch_sectors([a, b])
    assert len(offsets) == 2
    assert abs(offsets[0] - 1.00) < 0.01 and abs(offsets[1] - 1.05) < 0.01
    assert len(stitched.time) == len(a.time) + len(b.time)
    assert np.all(np.diff(stitched.time) > 0)  # sorted by time
    assert stitched.sector is None  # multi-sector
    # each sector normalized to ~1 before stitching, offsets NOT hidden
    half = len(a.time)
    assert abs(float(np.median(stitched.flux[:half])) - 1.0) < 0.01
    assert abs(float(np.median(stitched.flux[half:])) - 1.0) < 0.01


def test_stitch_sectors_single_and_empty():
    a = _sector_lc(1.02, 2459000.0)
    stitched, offsets = stitch_sectors([a])
    assert len(offsets) == 1 and abs(offsets[0] - 1.02) < 0.01
    with pytest.raises(ValueError):
        stitch_sectors([])


# -------------------------------------------------------------------- replay
def test_replay_record_is_complete(config):
    lc = _synthetic_lc(n=1000, dip_ppm=20000.0, period_d=2.5)
    pp = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30)
    rec = pp.replay_record
    for key in ("steps", "flatten_window_samples", "outliers_removed",
                "sector_offsets", "n_input_points", "n_output_points",
                "cadence_seconds", "max_trial_duration_days"):
        assert key in rec, f"replay record missing {key}"
    assert rec["n_input_points"] - rec["outliers_removed"] == rec["n_output_points"]
    assert rec["max_trial_duration_days"] == 0.30
    assert len(rec["steps"]) == 4
    assert any("flatten" in s for s in rec["steps"])
    assert any("remove_outliers" in s for s in rec["steps"])


def test_preprocess_is_deterministic(config):
    lc = _synthetic_lc(n=800, seed=21)
    a = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30)
    b = preprocess(lc, config.preprocessing, max_trial_duration_days=0.30)
    assert np.array_equal(a.time, b.time)
    assert np.array_equal(a.flux, b.flux)
    assert a.replay_record == b.replay_record