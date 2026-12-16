"""Source detection (R4): positive + negative, deblend, multi-scale merge."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from diffextract import extraction
from diffextract.extraction import extract, sn_map
from diffextract.models import DifferenceProduct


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



def _cand_near(cands, x, y, polarity=None, tol=1.0):
    out = [c for c in cands
           if math.hypot(c.x_pix - x, c.y_pix - y) <= tol
           and (polarity is None or c.polarity == polarity)]
    return out


def test_injected_point_detected(config, stack, injected_exposure, ground_truth):
    diff = _pipeline_diff(injected_exposure, config, stack)
    cands, _ = extract(diff, config)
    pt = ground_truth["injected_sources"][0]
    near = _cand_near(cands, pt["x_pix"], pt["y_pix"], polarity=+1)
    assert len(near) == 1
    c = near[0]
    assert c.snr > config.detection.snr_threshold  # ~55 in practice
    assert c.polarity == +1
    assert c.segment_mask.sum() >= config.detection.min_npixels


def test_clean_image_empty(config, stack, clean_exposure):
    diff = _pipeline_diff(clean_exposure, config, stack)
    cands, _ = extract(diff, config)
    assert cands == []


def test_negative_residual_detected(config, stack, injected_exposure, synthetic_from):
    # Remove a reference field star from the science image: the stack
    # still contains it -> negative residual at (15, 20).
    data = injected_exposure.data - _gauss(injected_exposure.data.shape, 15.0, 20.0, 4000.0, 2.0)
    exp = synthetic_from(data, exposure_id="neg-test")
    diff = _pipeline_diff(exp, config, stack)
    cands, _ = extract(diff, config)
    neg = _cand_near(cands, 15.0, 20.0, polarity=-1)
    assert len(neg) == 1
    assert neg[0].snr > config.detection.snr_threshold  # ~29 in practice


def test_positive_and_negative_both_present(config, stack, injected_exposure, synthetic_from):
    data = injected_exposure.data - _gauss(injected_exposure.data.shape, 15.0, 20.0, 4000.0, 2.0)
    exp = synthetic_from(data, exposure_id="pn-test")
    diff = _pipeline_diff(exp, config, stack)
    cands, _ = extract(diff, config)
    assert any(c.polarity > 0 for c in cands)
    assert any(c.polarity < 0 for c in cands)
    assert len(_cand_near(cands, 90.5, 34.5, polarity=+1)) == 1
    assert len(_cand_near(cands, 15.0, 20.0, polarity=-1)) == 1


def test_detect_negative_false_suppresses_negatives(config, stack, injected_exposure, synthetic_from):
    cfg2 = dataclasses.replace(
        config, detection=dataclasses.replace(config.detection, detect_negative=False)
    )
    data = injected_exposure.data - _gauss(injected_exposure.data.shape, 15.0, 20.0, 4000.0, 2.0)
    exp = synthetic_from(data, exposure_id="pn-off")
    diff = _pipeline_diff(exp, cfg2, stack)
    cands, _ = extract(diff, cfg2)
    assert not any(c.polarity < 0 for c in cands)
    assert any(c.polarity > 0 for c in cands)  # positives still detected


def test_multiscale_passes_merge_to_one(config, stack, injected_exposure):
    diff = _pipeline_diff(injected_exposure, config, stack)
    cands, _ = extract(diff, config)
    pos = [c for c in cands if c.polarity > 0]
    assert len(pos) == 1  # base + 2 smoothed scales merged within merge radius


def test_extended_source_larger_segment(config, stack, injected_exposure, extended_exposure):
    d1 = _pipeline_diff(injected_exposure, config, stack)
    c1, _ = extract(d1, config)
    d2 = _pipeline_diff(extended_exposure, config, stack)
    c2, _ = extract(d2, config)
    a_point = sum(int(c.segment_mask.sum()) for c in c1 if c.polarity > 0)
    a_ext = sum(int(c.segment_mask.sum()) for c in c2 if c.polarity > 0)
    assert a_ext > a_point  # sigma=5 source covers far more than sigma=2


def test_sn_map_zeroed_on_mask_and_zero_variance(config, injected_exposure):
    from diffextract.models import AlignmentReport

    data = np.full((128, 128), 10.0)
    var = np.full((128, 128), 25.0)
    mask = np.zeros((128, 128), dtype=bool)
    mask[6, 6] = True
    var[5, 5] = 0.0
    diff = DifferenceProduct(
        data=data, variance=var, mask=mask, wcs=injected_exposure.wcs,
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
    sn = sn_map(diff)
    assert sn[6, 6] == 0.0  # masked
    assert sn[5, 5] == 0.0  # zero variance
    assert sn[64, 64] == pytest.approx(2.0)  # 10 / sqrt(25)


def test_extract_without_wcs_raises(config, injected_exposure):
    from diffextract.models import AlignmentReport

    diff = DifferenceProduct(
        data=np.zeros((128, 128)), variance=np.full((128, 128), 25.0),
        mask=np.zeros((128, 128), dtype=bool), wcs=None,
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
    with pytest.raises(ValueError, match="no WCS"):
        extract(diff, config)
