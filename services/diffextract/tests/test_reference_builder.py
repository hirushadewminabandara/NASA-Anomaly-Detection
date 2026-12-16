"""Reference builder (R1): stacking, variance reduction, clipping, epochs."""

from __future__ import annotations

import numpy as np
import pytest

from diffextract.models import ExposureInput, RegistrationError
from diffextract.reference_builder import build_reference


def _exp_like(base, data=None, *, exposure_id=None, mjd=None, wcs=None):
    return ExposureInput(
        exposure_id=exposure_id or base.exposure_id + "-copy",
        data=(base.data if data is None else data).copy() if isinstance(data, np.ndarray) or data is None else data,
        variance=base.variance.copy(),
        wcs=wcs if wcs is not None else base.wcs,
        wcs_error=None,
        mjd_tdb=mjd if mjd is not None else base.mjd_tdb,
        exptime=base.exptime,
        filter_id=base.filter_id,
        bandpass_version=base.bandpass_version,
        survey=base.survey,
        saturation_level_adu=base.saturation_level_adu,
        psf_sigma_pix=base.psf_sigma_pix,
    )


def test_stack5_variance_reduces(config, stack):
    ref = build_reference(stack, config)
    # R1 baseline: sum(var)/N^2 = 5*25/25 = 5. Median/MAD clipping at
    # small n is conservative and may drop a sample at some pixels
    # (documented), so the band is [4.5, 13.5] with mean near 5-6.
    assert ref.variance.min() >= 4.5
    assert ref.variance.max() <= 13.5
    assert 5.0 <= ref.variance.mean() <= 6.5
    assert ref.n_exposures == 5
    assert bool(ref.coverage_mask.all())


def test_single_exposure_passthrough(config, stack):
    ref = build_reference([stack[0]], config)
    assert "SINGLE_EPOCH_REFERENCE" in ref.quality_flags
    assert np.array_equal(ref.data, stack[0].data)
    assert np.array_equal(ref.variance, stack[0].variance)
    assert ref.epochs == (stack[0].mjd_tdb,)
    assert ref.n_exposures == 1


def test_epochs_present_and_sorted(config, stack):
    ref = build_reference(stack, config)
    assert ref.epochs == tuple(sorted(e.mjd_tdb for e in stack))
    assert list(ref.epochs) == [61001.0, 61002.0, 61003.0, 61004.0, 61005.0]


def test_outlier_rejected_by_clipping(config, stack):
    # +500 ADU in one exposure at (64, 64). Mean-based clipping cannot
    # reject a single outlier at n=5 (masking); median/MAD must.
    base = stack[0]
    data = base.data.copy()
    data[64, 64] += 500.0
    outlier = _exp_like(base, data, exposure_id="exp_outlier", mjd=61006.0)
    ref = build_reference(stack + [outlier], config)
    clean_mean = float(np.mean([s.data[64, 64] for s in stack]))
    # Biased (unclipped) mean would sit near clean_mean + 500/6 ~ +83.
    assert abs(float(ref.data[64, 64]) - clean_mean) < 8.0
    assert float(ref.data[64, 64]) < 120.0


def test_transient_contamination_flagged(config, stack):
    # A broad +200 ADU bump (sigma 20 pix, >>1% of pixels) in one
    # exposure must flag that exposure (section 3.4: flag, never hide).
    base = stack[0]
    yy, xx = np.mgrid[0:128, 0:128]
    bump = 200.0 * np.exp(-(((xx - 64.0) ** 2 + (yy - 64.0) ** 2) / (2 * 20.0 ** 2)))
    exp = _exp_like(base, base.data + bump, exposure_id="exp_transient", mjd=61006.0)
    ref = build_reference(stack + [exp], config)
    assert "exp_transient" in ref.contamination_flags
    # The robust stack itself stays at background level under the bump.
    assert float(ref.data[64, 64]) < 130.0


def test_empty_stack_raises(config):
    with pytest.raises(ValueError, match="empty"):
        build_reference([], config)


def test_shape_mismatch_raises(config, stack):
    a = _exp_like(stack[0], stack[0].data[:64, :])
    with pytest.raises(ValueError, match="shape"):
        build_reference([stack[0], a], config)


def test_inconsistent_wcs_raises(config, stack):
    from astropy.wcs import WCS

    # Fresh WCS from the header with a shifted CRVAL: WCS.copy() shares
    # the CRVAL buffer in astropy 8 (mutating it mutated the session
    # fixture - found by the first pytest run).
    hdr = stack[0].wcs.to_header()
    hdr["CRVAL1"] = float(hdr["CRVAL1"]) + 0.01
    w = WCS(hdr)
    other = _exp_like(stack[1], wcs=w, mjd=61006.0)
    with pytest.raises(RegistrationError, match="inconsistent WCS"):
        build_reference([stack[0], other], config)


def test_no_wcs_in_stack_raises(config, stack):
    none_wcs = _exp_like(stack[0], wcs=None)
    none_wcs = ExposureInput(
        exposure_id=none_wcs.exposure_id, data=none_wcs.data, variance=none_wcs.variance,
        wcs=None, wcs_error="no WCS", mjd_tdb=61006.0, exptime=300.0, filter_id="F158",
        bandpass_version="roman-sim-1", survey="ROMAN-SIM",
    )
    with pytest.raises(RegistrationError, match="no WCS"):
        build_reference([stack[0], none_wcs], config)
