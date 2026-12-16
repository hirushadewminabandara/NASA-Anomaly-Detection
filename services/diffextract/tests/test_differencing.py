"""PSF-matched differencing (R3): zero difference, kernels, propagation."""

from __future__ import annotations

import math

import numpy as np
import pytest

from diffextract import differencing
from diffextract.models import AlignmentReport, DifferenceProduct, ReferenceProduct
from diffextract.reference_builder import build_reference
from diffextract.wcs_registration import AlignedScience, align


def _report(**kw) -> AlignmentReport:
    base = dict(
        science_wcs_valid=True, reference_wcs_valid=True,
        input_offsets_pix=(0.0, 0.0), input_offsets_arcsec=(0.0, 0.0),
        residual_offset_pix=(0.0, 0.0), residual_offset_arcsec=0.0,
        bad_astrometry=False, shifted=False, reason=None,
        algorithm_version="test",
    )
    base.update(kw)
    return AlignmentReport(**base)


def _ref_from(data, variance, wcs, *, psf=2.0, coverage=None):
    h, w = data.shape
    return ReferenceProduct(
        data=data, variance=variance,
        coverage_mask=np.ones((h, w), dtype=bool) if coverage is None else coverage,
        psf_sigma_pix=psf, epochs=(61001.0,), contamination_flags=(),
        quality_flags=(), n_exposures=1, wcs=wcs,
    )


def _aligned(data, variance, mask=None) -> AlignedScience:
    h, w = np.shape(data)
    return AlignedScience(
        data=np.asarray(data, dtype=float),
        variance=np.asarray(variance, dtype=float),
        mask=np.zeros((h, w), dtype=bool) if mask is None else mask,
        report=_report(),
    )


def test_identical_science_reference_zero_difference(config, stack):
    ref = build_reference([stack[0]], config)  # passthrough, psf 2.0
    aligned = _aligned(stack[0].data, stack[0].variance)
    diff = differencing.differ(aligned, stack[0].psf_sigma_pix, ref, config)
    assert diff.kernel_sigma_pix == 0.0
    assert np.all(diff.data == 0.0)  # exact: identity kernel, no convolution
    assert np.all(diff.variance == stack[0].variance + ref.variance + 0.1 * ref.variance)


def test_kernel_sigma_formula(config):
    assert differencing.kernel_sigma(2.0, 2.0, 6.0) == 0.0
    assert differencing.kernel_sigma(2.5, 2.0, 6.0) == pytest.approx(math.sqrt(2.25))
    assert differencing.kernel_sigma(3.0, 2.0, 6.0) == pytest.approx(math.sqrt(5.0))
    # Cap: never exceeds kernel_sigma_max.
    assert differencing.kernel_sigma(10.0, 2.0, 6.0) == 6.0
    # Science narrower than reference: no imaginary kernel.
    assert differencing.kernel_sigma(1.5, 2.0, 6.0) == 0.0


def test_injected_source_residual_peak(config, stack, injected_exposure, ground_truth):
    ref = build_reference(stack, config)
    aligned = align(injected_exposure, ref.wcs, config)
    diff = differencing.differ(aligned, injected_exposure.psf_sigma_pix, ref, config)
    gx, gy = ground_truth["injected_sources"][0]["x_pix"], ground_truth["injected_sources"][0]["y_pix"]
    # Peak of |diff| within 2 pix of the injected position.
    box = diff.data[int(gy) - 2:int(gy) + 3, int(gx) - 2:int(gx) + 3]
    py, px = np.unravel_index(np.argmax(np.abs(box)), box.shape)
    assert abs(px + int(gx) - 2 - gx) <= 1.0
    assert abs(py + int(gy) - 2 - gy) <= 1.0
    assert float(diff.data.max()) > 200.0  # injected peak ~318 ADU


def test_variance_propagation_formula(config, injected_exposure):
    wcs = injected_exposure.wcs
    var_sci = np.full((128, 128), 4.0)
    var_ref = np.full((128, 128), 9.0)
    ref = _ref_from(np.zeros((128, 128)), var_ref, wcs)
    aligned = _aligned(np.zeros((128, 128)), var_sci)
    diff = differencing.differ(aligned, 2.0, ref, config)
    # Identity kernel: var_diff = 4 + 9 + 0.1*9 = 13.9 exactly.
    assert np.allclose(diff.variance, 13.9)


def test_mask_propagation(config, injected_exposure):
    wcs = injected_exposure.wcs
    data = np.zeros((128, 128))
    ref_data = data.copy()
    ref_data[30, 30] = np.nan  # non-finite reference pixel
    coverage = np.ones((128, 128), dtype=bool)
    coverage[20, 20] = False  # uncovered reference pixel
    ref = _ref_from(ref_data, np.full((128, 128), 9.0), wcs, coverage=coverage)
    mask = np.zeros((128, 128), dtype=bool)
    mask[10, 10] = True  # science mask
    aligned = _aligned(data, np.full((128, 128), 4.0), mask=mask)
    diff = differencing.differ(aligned, 2.0, ref, config)
    assert diff.mask[10, 10]   # science mask propagated
    assert diff.mask[20, 20]   # uncovered reference
    assert diff.mask[30, 30]   # non-finite reference
    assert not diff.mask[64, 64]


def test_sign_algorithm_and_wcs(config, stack):
    ref = build_reference([stack[0]], config)
    aligned = _aligned(stack[0].data, stack[0].variance)
    diff = differencing.differ(aligned, 2.0, ref, config)
    assert diff.sign == "science_minus_reference"  # section 4.1 convention
    assert diff.algorithm == "simplified_psf_match"  # config-pinned (R3 gap)
    assert diff.wcs is ref.wcs  # difference lives on the reference grid


def test_psf_mismatch_applies_kernel(config, injected_exposure):
    ref = build_reference([injected_exposure], config)  # psf 2.0
    aligned = _aligned(injected_exposure.data, injected_exposure.variance)
    diff = differencing.differ(aligned, 3.0, ref, config)  # science psf 3.0
    expected_sigma = math.sqrt(9.0 - 4.0)
    assert diff.kernel_sigma_pix == pytest.approx(expected_sigma)
    # Kernel actually convolved the reference: difference is NOT the raw
    # pixel difference any more.
    assert not np.allclose(diff.data, injected_exposure.data - ref.data)
