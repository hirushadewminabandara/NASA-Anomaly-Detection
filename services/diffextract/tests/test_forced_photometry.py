"""Forced aperture photometry (R5): recovery, non-detections, states."""

from __future__ import annotations

import math

import numpy as np
import pytest

from diffextract import forced_photometry
from diffextract.models import MeasurementStatus


def _pipeline_diff(exposure, config, stack):
    """reference -> registration -> differencing for one exposure."""
    from diffextract import differencing
    from diffextract.reference_builder import build_reference
    from diffextract.wcs_registration import align

    ref = build_reference(stack, config)
    aligned = align(exposure, ref.wcs, config)
    psf = exposure.psf_sigma_pix or config.psf.science_sigma_pix
    return differencing.differ(aligned, psf, ref, config)


def _gauss(shape, x0, y0, total, sigma):
    import numpy as np

    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
    return (total / (2 * np.pi * sigma ** 2)) * np.exp(
        -(((xx - x0) ** 2 + (yy - y0) ** 2) / (2.0 * sigma ** 2))
    )



SAT = 60000.0


def _forced(diff, positions, config, science_data=None, **kw):
    return forced_photometry.forced_measure(
        diff.data, diff.variance, positions, config,
        wcs=diff.wcs, science_data=science_data, saturation_level=SAT, **kw,
    )


def test_forced_at_source_recovers_flux(config, stack, injected_exposure, ground_truth):
    diff = _pipeline_diff(injected_exposure, config, stack)
    pt = ground_truth["injected_sources"][0]
    fr = _forced(diff, [(pt["x_pix"], pt["y_pix"])], config,
                 science_data=injected_exposure.data)[0]
    assert fr.measurement_status is MeasurementStatus.MEASURED
    assert fr.is_upper_limit is False
    # r=3 aperture of the 8000 ADU source: ~67.5% ~ 5400 ADU.
    assert fr.flux_adu == pytest.approx(8000.0 * (1 - math.exp(-9 / 8)), rel=0.10)
    assert fr.snr > 5.0
    assert fr.ra_deg is not None and fr.dec_deg is not None
    assert fr.ra_deg == pytest.approx(pt["ra_deg"], abs=0.01)


def test_forced_no_source_is_non_detection(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    fr = _forced(diff, [(120.0, 120.0)], config, science_data=injected_exposure.data)[0]
    assert fr.measurement_status is MeasurementStatus.NON_DETECTION
    assert fr.is_upper_limit is True
    assert fr.flux_adu is None
    assert fr.flux_njy is None
    assert fr.limiting_flux_njy_5sigma is not None
    assert fr.limiting_flux_njy_5sigma > 0.0
    assert fr.snr is not None and abs(fr.snr) < 5.0


def test_forced_out_of_bounds(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    fr = _forced(diff, [(200.0, 200.0)], config, science_data=injected_exposure.data)[0]
    assert fr.measurement_status is MeasurementStatus.UNAVAILABLE
    assert "OUT_OF_BOUNDS" in fr.quality_flags
    assert fr.flux_adu is None


def test_forced_masked_pixel(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    var = diff.variance.copy()
    var[50, 50] = 0.0
    fr = forced_photometry.forced_measure(
        diff.data, var, [(50.0, 50.0)], config,
        wcs=diff.wcs, saturation_level=SAT,
    )[0]
    assert fr.measurement_status is MeasurementStatus.MASKED
    assert "MASKED_PIXEL" in fr.quality_flags


def test_forced_saturated(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    sci = injected_exposure.data.copy()
    sci[70, 70] = 65000.0  # saturated pixel inside the r=3 aperture
    fr = _forced(diff, [(70.0, 70.0)], config, science_data=sci)[0]
    assert fr.measurement_status is MeasurementStatus.SATURATED
    assert "SATURATED" in fr.quality_flags


def test_forced_bad_astrometry_downgrades(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    pt = ground_truth_pt = None
    fr = _forced(diff, [(90.5, 34.5)], config, science_data=injected_exposure.data,
                 bad_astrometry=True)[0]
    # BAD_ASTROMETRY maps to UNAVAILABLE and outranks MEASURED (R6).
    assert fr.measurement_status is MeasurementStatus.UNAVAILABLE


def test_forced_flux_recovery_synthetic(config, injected_exposure):
    # Known 6000 ADU Gaussian at (50, 50) on a flat difference.
    data = _gauss((128, 128), 50.0, 50.0, 6000.0, 2.0)
    from diffextract.models import AlignmentReport, DifferenceProduct

    diff = DifferenceProduct(
        data=data, variance=np.full((128, 128), 30.5),
        mask=np.zeros((128, 128), dtype=bool), wcs=injected_exposure.wcs,
        psf_sigma_pix=2.0, kernel_sigma_pix=0.0, algorithm="test",
        sign="science_minus_reference",
        alignment=AlignmentReport(
            science_wcs_valid=True, reference_wcs_valid=True,
            input_offsets_pix=(0.0, 0.0), input_offsets_arcsec=(0.0, 0.0),
            residual_offset_pix=(0.0, 0.0), residual_offset_arcsec=0.0,
            bad_astrometry=False, shifted=False, reason=None,
            algorithm_version="test",
        ),
    )
    fr = forced_photometry.forced_measure(
        diff.data, diff.variance, [(50.0, 50.0)], config,
        wcs=diff.wcs, saturation_level=SAT,
    )[0]
    assert fr.measurement_status is MeasurementStatus.MEASURED
    expected = 6000.0 * (1 - math.exp(-9 / 8))
    assert fr.flux_adu == pytest.approx(expected, rel=0.10)
