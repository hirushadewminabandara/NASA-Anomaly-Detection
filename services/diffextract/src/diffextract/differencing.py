"""PSF-matched subtraction (R3).

Simplified PSF-matched differencing: a Gaussian kernel is built from
the science and reference PSF widths, the reference is convolved with
it, and the result is subtracted. The parent section 3.4 names SFFT as
the default algorithm and ZOGY as fallback - the scaffold records
``algorithm = "simplified_psf_match"`` (pinned in config) and the gap
is recorded in TODO.md.

Variance propagation (documented approximation):

    var_diff = var_sci + var_ref_conv + inflation * var_ref_conv

where ``var_ref_conv`` is the reference variance propagated through the
squared kernel (independent-noise linear propagation), and the
config-driven ``inflation`` term approximates the PSF-match correlation
noise the independent-propagation ignores.

The difference sign is ``science_minus_reference`` - section 4.1's only
convention, enforced by config validation. Mask propagation: the union
of the science mask, non-finite reference pixels and uncovered
reference pixels. The difference lives on the reference (aligned) grid,
so it carries the reference WCS.

Identical science and reference (same PSF) produce an exactly zero
difference: the kernel is the identity and no convolution is applied.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import fftconvolve

from diffextract.config import DiffExtractConfig
from diffextract.models import DifferenceProduct, ReferenceProduct
from diffextract.wcs_registration import AlignedScience

_KERNEL_EPS = 1e-6


def make_kernel(sigma_pix: float, size_factor: int) -> np.ndarray | None:
    """Normalized 2D Gaussian kernel, or None (identity) for ~zero width."""
    if sigma_pix < _KERNEL_EPS:
        return None
    half = max(1, int(math.ceil(size_factor * sigma_pix)))
    y, x = np.mgrid[-half : half + 1, -half : half + 1]
    k = np.exp(-((x.astype(float) ** 2 + y.astype(float) ** 2) / (2.0 * sigma_pix**2)))
    return k / k.sum()


def kernel_sigma(science_psf_pix: float, reference_psf_pix: float, cap: float) -> float:
    """Gaussian kernel width: sqrt(sci^2 - ref^2), capped (documented)."""
    sigma2 = max(science_psf_pix**2 - reference_psf_pix**2, 0.0)
    return min(math.sqrt(sigma2), cap)


def differ(
    aligned: AlignedScience,
    science_psf_sigma_pix: float,
    reference: ReferenceProduct,
    config: DiffExtractConfig,
) -> DifferenceProduct:
    """Subtract the (kernel-convolved) reference from the aligned science."""
    cfg = config.differencing
    sigma_k = kernel_sigma(science_psf_sigma_pix, reference.psf_sigma_pix, cfg.kernel_sigma_max)
    kernel = make_kernel(sigma_k, cfg.kernel_size_factor)

    if kernel is None:
        ref_conv = reference.data
        var_ref_conv = reference.variance
    else:
        ref_conv = fftconvolve(reference.data, kernel, mode="same")
        # Variance of a weighted sum of independent noises: sum w_i^2 var_i.
        var_ref_conv = fftconvolve(reference.variance, kernel**2, mode="same")

    diff = aligned.data - ref_conv
    var_diff = aligned.variance + var_ref_conv + cfg.psf_match_inflation * var_ref_conv

    mask = aligned.mask.copy()
    mask |= ~np.isfinite(reference.data)
    mask |= ~reference.coverage_mask

    return DifferenceProduct(
        data=diff,
        variance=var_diff,
        mask=mask,
        wcs=reference.wcs,
        psf_sigma_pix=science_psf_sigma_pix,
        kernel_sigma_pix=sigma_k,
        algorithm=config.engine.differencing_algorithm,
        sign=config.engine.difference_sign,
        alignment=aligned.report,
    )