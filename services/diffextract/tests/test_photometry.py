"""Multi-method photometry (R5): aperture, Kron, PSF, CoG correction."""

from __future__ import annotations

import math

import numpy as np
import pytest

from diffextract import extraction, photometry
from diffextract.models import (
    AlignmentReport, Candidate, DifferenceProduct, PhotometryMethod,
)
from diffextract.quality import disk_mask

from conftest import AVSC_PATH  # noqa: F401  (path constants live in conftest)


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



def _dummy_report():
    return AlignmentReport(
        science_wcs_valid=True, reference_wcs_valid=True,
        input_offsets_pix=(0.0, 0.0), input_offsets_arcsec=(0.0, 0.0),
        residual_offset_pix=(0.0, 0.0), residual_offset_arcsec=0.0,
        bad_astrometry=False, shifted=False, reason=None,
        algorithm_version="test",
    )


def _synthetic_diff(injected_exposure, total=5000.0, x=64.0, y=64.0, sigma=2.0):
    data = _gauss((128, 128), x, y, total, sigma)
    var = np.full((128, 128), 30.5)
    diff = DifferenceProduct(
        data=data, variance=var, mask=np.zeros((128, 128), dtype=bool),
        wcs=injected_exposure.wcs, psf_sigma_pix=2.0, kernel_sigma_pix=0.0,
        algorithm="test", sign="science_minus_reference", alignment=_dummy_report(),
    )
    sn = data / math.sqrt(30.5)
    return diff, sn


def _candidate_at(diff, x, y, radius=4.0):
    sky = diff.wcs.pixel_to_world(x, y)
    return Candidate(
        x_pix=x, y_pix=y, ra_deg=float(sky.ra.deg), dec_deg=float(sky.dec.deg),
        polarity=+1, snr=50.0, segment_label=1,
        segment_mask=disk_mask(diff.data.shape, x, y, radius),
        covariance_pix2=(4.0, 0.0, 4.0),
    )


def test_known_flux_aperture_kron_psf(config, injected_exposure):
    total = 5000.0
    diff, sn = _synthetic_diff(injected_exposure, total=total)
    cand = _candidate_at(diff, 64.0, 64.0)
    pr = photometry.measure(cand, diff, sn, config)

    # Aperture series: r=3 captures 1 - exp(-9/8) = 67.45% of a sigma=2 Gaussian.
    expected_r3 = total * (1.0 - math.exp(-9.0 / 8.0))
    radii = config.photometry.aperture_radii_pix
    idx = radii.index(config.photometry.small_aperture_pix)
    assert pr.aperture_fluxes_adu[idx] == pytest.approx(expected_r3, rel=0.05)

    # Kron flux ~ total (within 5%).
    assert pr.method is PhotometryMethod.KRON
    assert pr.flux_adu == pytest.approx(total, rel=0.05)

    # PSF alternative measurement retained and accurate (within 5%).
    assert pr.psf_fit_flux_adu == pytest.approx(total, rel=0.05)
    assert pr.flux_err_adu is not None and pr.flux_err_adu > 0
    assert pr.snr == pytest.approx(pr.flux_adu / pr.flux_err_adu, rel=1e-6)


def test_kron_radius_and_flux_injected(config, stack, injected_exposure, ground_truth):
    diff = _pipeline_diff(injected_exposure, config, stack)
    cands, sn = extraction.extract(diff, config)
    pt = ground_truth["injected_sources"][0]
    c = next(c for c in cands if c.polarity > 0)
    pr = photometry.measure(c, diff, sn, config)
    # Measured 0.160 arcsec; the 5-sigma-contour segment truncates the
    # profile, biasing the Kron moment low (documented band).
    assert pr.kron_radius_arcsec is not None
    assert 0.10 <= pr.kron_radius_arcsec <= 0.30
    expected_njy = pt["total_flux_adu"] * config.photometry.adu_to_njy
    assert pr.flux_njy == pytest.approx(expected_njy, rel=0.05)  # 2.3% in practice


def test_cog_correction_increases_small_aperture_toward_total(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    cands, sn = extraction.extract(diff, config)
    c = next(c for c in cands if c.polarity > 0)
    pr = photometry.measure(c, diff, sn, config)
    radii = config.photometry.aperture_radii_pix
    idx = radii.index(config.photometry.small_aperture_pix)
    small = pr.aperture_fluxes_adu[idx]
    # The growth curve climbs from the small aperture toward the total,
    # and the primary (Kron) measurement sits above the raw small aperture.
    assert pr.growth_curve  # provenance retained
    assert pr.growth_curve[-1][1] > small
    assert pr.flux_adu > small
    assert pr.cog_correction_applied is True
    # Growth curve monotonic in radius and flux.
    rs = [r for (r, _) in pr.growth_curve]
    fs = [f for (_, f) in pr.growth_curve]
    assert rs == sorted(rs)
    assert fs == sorted(fs)


def test_negative_source_flux_recovered(config, stack, injected_exposure, synthetic_from):
    # Polarity-aware CoG correction (or PSF) must recover the negative
    # residual flux within 10% - the old circular correction returned
    # only the 67% small-aperture fraction.
    data = injected_exposure.data - _gauss(injected_exposure.data.shape, 15.0, 20.0, 4000.0, 2.0)
    exp = synthetic_from(data, exposure_id="neg-photo")
    diff = _pipeline_diff(exp, config, stack)
    cands, sn = extraction.extract(diff, config)
    neg = next(c for c in cands if c.polarity < 0)
    pr = photometry.measure(neg, diff, sn, config)
    assert pr.flux_adu < 0.0
    assert pr.flux_adu == pytest.approx(-4000.0, rel=0.10)


def test_detection_fields_not_upper_limit(config, injected_exposure):
    diff, sn = _synthetic_diff(injected_exposure)
    cand = _candidate_at(diff, 64.0, 64.0)
    pr = photometry.measure(cand, diff, sn, config)
    assert pr.is_upper_limit is False
    assert pr.limiting_flux_njy_5sigma is not None
    assert pr.limiting_flux_njy_5sigma > 0.0
    assert pr.measurement_status.value == "MEASURED"
    assert pr.measurement_status_reason is None
    assert pr.trail_length_arcsec is None  # trail fitting deferred (TODO)


def test_shape_sanity(config, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack=None) if False else None
    # (pipeline built in the kron test; here use the synthetic source)
    diff, sn = _synthetic_diff(injected_exposure)
    cand = _candidate_at(diff, 64.0, 64.0)
    pr = photometry.measure(cand, diff, sn, config)
    scale = 0.11
    # 2-sigma diameter of a sigma=2 pix Gaussian ~ 2*2*0.11 = 0.44 arcsec
    assert pr.shape_a_arcsec == pytest.approx(0.44, rel=0.35)
    assert pr.shape_b_arcsec == pytest.approx(0.44, rel=0.35)
    assert pr.r90_arcsec is not None
    assert 0.3 <= pr.r90_arcsec <= 0.7  # 90% EE of sigma=2: ~2.15 sigma
    assert pr.shape_theta_deg is not None and math.isfinite(pr.shape_theta_deg)
