"""WCS-based registration (R2): offsets, shifts, BAD_ASTROMETRY."""

from __future__ import annotations

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS

from diffextract.models import ExposureInput, RegistrationError
from diffextract.wcs_registration import (
    SHIFT_TOLERANCE_PIX,
    align,
    build_wcs,
    pixel_scale_arcsec,
    validate_wcs,
)

DEG_PER_PIX = 0.11 / 3600.0  # fixture pixel scale


def _shifted_wcs(base_wcs, d_ra_deg: float, d_dec_deg: float = 0.0) -> WCS:
    """A FRESH WCS from the header with shifted CRVAL.

    WCS.copy() shares the CRVAL buffer in astropy 8 (mutating the copy
    mutated the session fixture - found by the first pytest run), so
    tests rebuild from the header instead of copy+mutate.
    """
    hdr = base_wcs.to_header()
    hdr["CRVAL1"] = float(hdr["CRVAL1"]) + d_ra_deg
    hdr["CRVAL2"] = float(hdr["CRVAL2"]) + d_dec_deg
    return WCS(hdr)


def _sci_with_crval_shift(base, d_ra_deg: float, d_dec_deg: float = 0.0) -> ExposureInput:
    """ExposureInput whose WCS has a shifted CRVAL (known pixel offset)."""
    w = _shifted_wcs(base.wcs, d_ra_deg, d_dec_deg)
    return ExposureInput(
        exposure_id="shifted-sci", data=base.data.copy(), variance=base.variance.copy(),
        wcs=w, wcs_error=None, mjd_tdb=base.mjd_tdb, exptime=base.exptime,
        filter_id=base.filter_id, bandpass_version=base.bandpass_version,
        survey=base.survey, saturation_level_adu=base.saturation_level_adu,
        psf_sigma_pix=base.psf_sigma_pix,
    )


def test_zero_offset_clean(injected_exposure, stack, config):
    aligned = align(injected_exposure, stack[0].wcs, config)
    ox, oy = aligned.report.input_offsets_pix
    assert abs(ox) < 1e-6 and abs(oy) < 1e-6
    assert aligned.report.shifted is False
    assert aligned.report.bad_astrometry is False
    assert aligned.report.residual_offset_arcsec < 1e-6
    assert aligned.data.shape == injected_exposure.data.shape


def test_known_pixel_offset_recovered(injected_exposure, stack, config):
    # CRVAL1 += 0.0001 deg maps the reference center to a science pixel
    # offset by -delta/cdelt1 = +3.2727 pix.
    d = 0.0001
    expected = -d / (-DEG_PER_PIX)  # +3.2727 pix
    assert 0.5 < expected < config.registration.max_shift_pix  # shiftable band
    sci = _sci_with_crval_shift(injected_exposure, d)
    aligned = align(sci, stack[0].wcs, config)
    ox, oy = aligned.report.input_offsets_pix
    assert ox == pytest.approx(expected, abs=0.05)
    assert abs(oy) < 0.05
    assert aligned.report.shifted is True
    # The WCS-model residual collapses after the exact shift.
    assert aligned.report.residual_offset_arcsec < 1e-6
    assert aligned.report.bad_astrometry is False  # 0.36 arcsec < 0.5 bound
    assert aligned.data.shape == sci.data.shape


def test_sub_pixel_tolerance_no_shift(injected_exposure, stack, config):
    # 3e-6 deg ~ 0.098 pix <= SHIFT_TOLERANCE_PIX: no shift applied.
    sci = _sci_with_crval_shift(injected_exposure, 3e-6)
    aligned = align(sci, stack[0].wcs, config)
    assert aligned.report.shifted is False
    ox, _ = aligned.report.input_offsets_pix
    assert 0.05 < abs(ox) <= SHIFT_TOLERANCE_PIX
    assert aligned.report.bad_astrometry is False


def test_unshiftable_offset_bad_astrometry(injected_exposure, stack, config):
    # 0.005 deg ~ 163.6 pix > max_shift_pix (8): flagged, not shifted.
    sci = _sci_with_crval_shift(injected_exposure, 0.005)
    aligned = align(sci, stack[0].wcs, config)
    assert aligned.report.bad_astrometry is True
    assert aligned.report.shifted is False
    assert "max_shift_pix" in (aligned.report.reason or "")


def test_invalid_science_wcs_raises(injected_exposure, stack, config):
    sci = ExposureInput(
        exposure_id="no-wcs", data=injected_exposure.data.copy(),
        variance=injected_exposure.variance.copy(), wcs=None, wcs_error="no WCS object",
        mjd_tdb=injected_exposure.mjd_tdb, exptime=300.0, filter_id="F158",
        bandpass_version="roman-sim-1", survey="ROMAN-SIM",
    )
    with pytest.raises(RegistrationError, match="science WCS invalid"):
        align(sci, stack[0].wcs, config)


def test_bad_wcs_fixture_has_no_wcs(bad_wcs_exposure):
    # The adapter converts the corrupt header (CDELT=0) into wcs=None +
    # a reason instead of crashing the loader (R2).
    assert bad_wcs_exposure.wcs is None
    assert bad_wcs_exposure.wcs_error is not None
    assert "CDELT" in bad_wcs_exposure.wcs_error or "singular" in bad_wcs_exposure.wcs_error.lower()


def test_validate_wcs_valid(injected_exposure):
    valid, reason = validate_wcs(injected_exposure.wcs)
    assert valid is True
    assert reason is None


def test_validate_wcs_zero_cdelt():
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    w.wcs.crval = [150.0, 2.0]
    w.wcs.crpix = [64.5, 64.5]
    w.wcs.cdelt = [0.0, 0.0]
    valid, reason = validate_wcs(w)
    assert valid is False
    assert "CDELT" in reason


def test_validate_wcs_empty_header():
    valid, reason = validate_wcs(WCS(fits.Header()))
    assert valid is False
    assert reason is not None


def test_validate_wcs_none():
    valid, reason = validate_wcs(None)
    assert valid is False


def test_pixel_scale_arcsec(injected_exposure):
    scale = pixel_scale_arcsec(injected_exposure.wcs)
    assert scale == pytest.approx(0.11, abs=1e-3)


def test_build_wcs_from_header(injected_exposure):
    hdr = injected_exposure.wcs.to_header()
    w = build_wcs(hdr)
    valid, reason = validate_wcs(w)
    assert valid, reason
