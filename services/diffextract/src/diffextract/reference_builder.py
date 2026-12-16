"""Deep same-band reference builder (R1).

Stacks quality-screened exposures with configurable sigma clipping.
Variance of the stacked reference = sum of input variances / N^2, with
the clipping correction replacing N by the per-pixel effective count
N_eff (documented: with no clipping, N_eff == N and the formula reduces
to the R1 baseline).

Section 3.5 point 1: reference epochs are LISTED (sorted MJD-TDB tuple)
so a transient in the template is detectable as provenance, never
silently averaged away; contaminated exposures are flagged
(``contamination_flags``), never hidden - a transient-contaminated
template produces negative residual detections, which the extraction
module retains (section 3.4).

Single exposure -> passthrough with the SINGLE_EPOCH_REFERENCE quality
flag (R1).
"""

from __future__ import annotations

import warnings

import numpy as np

from diffextract.config import DiffExtractConfig
from diffextract.models import ExposureInput, ReferenceProduct, RegistrationError


def _wcs_signature(wcs) -> tuple:
    return (
        tuple(str(c).strip().upper() for c in wcs.wcs.ctype),
        tuple(round(float(v), 10) for v in wcs.wcs.crval),
        tuple(round(float(v), 10) for v in wcs.wcs.crpix),
        tuple(round(float(v), 14) for v in wcs.wcs.cdelt),
    )


def build_reference(
    exposures: list[ExposureInput],
    config: DiffExtractConfig,
) -> ReferenceProduct:
    """Build the stacked reference product from quality-screened exposures.

    Raises ValueError on an empty stack, mismatched shapes or an
    inconsistent stack WCS (the scaffold requires one shared WCS grid;
    distortion-aware per-exposure resampling is a TODO gap).
    """
    if not exposures:
        raise ValueError("reference stack is empty; need at least one exposure")

    shapes = {tuple(e.data.shape) for e in exposures}
    if len(shapes) > 1:
        raise ValueError(f"stack exposures must share one shape, got {sorted(shapes)}")
    shape = next(iter(shapes))

    sigs = set()
    for e in exposures:
        if e.wcs is None:
            raise RegistrationError(
                f"stack exposure {e.exposure_id!r} has no WCS; reference building requires one"
            )
        sigs.add(_wcs_signature(e.wcs))
    if len(sigs) > 1:
        raise RegistrationError("stack exposures have inconsistent WCS grids")

    cfg = config.reference
    n = len(exposures)
    stack = np.stack([np.asarray(e.data, dtype=float) for e in exposures])  # (N, H, W)
    var_stack = np.stack([np.asarray(e.variance, dtype=float) for e in exposures])
    if not np.all(np.isfinite(var_stack)) or np.any(var_stack < 0.0):
        raise ValueError("exposure variance planes must be finite and >= 0")

    finite = np.isfinite(stack)
    values = np.where(finite, stack, np.nan)
    retained = finite.copy()

    # Iterative per-pixel sigma clipping across the stack.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN slices during clipping
        for _ in range(cfg.sigma_clip_iterations):
            counts = retained.sum(axis=0)
            with np.errstate(invalid="ignore"):
                # Median/MAD clipping center: a MEAN-based clip is
                # provably unable to reject a single outlier at n=5 -
                # the outlier inflates mean and std until it survives
                # its own 3-sigma test (masking). Median + 1.4826*MAD
                # is robust (fix required by the outlier-rejection
                # acceptance criterion; found while writing the tests).
                med = np.where(
                    counts > 0,
                    np.nanmedian(np.where(retained, values, np.nan), axis=0),
                    np.nan,
                )
                dev = np.abs(np.where(retained, values - med, np.nan))
                mad = np.where(counts > 0, np.nanmedian(dev, axis=0), np.nan)
                scale = 1.4826 * mad
            clipped = (
                retained
                & np.isfinite(med)
                & (np.abs(values - med) > cfg.sigma_clip_sigma * scale)
                & (scale > 0.0)
            )
            if not np.any(clipped):
                break
            retained &= ~clipped

    counts = retained.sum(axis=0).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        data = np.where(counts > 0, np.nansum(np.where(retained, values, 0.0), axis=0)
                         / np.maximum(counts, 1.0), 0.0)
        # R1: sum of input variances / N^2; clipping correction: N_eff.
        variance = np.where(
            counts > 0,
            np.nansum(np.where(retained, var_stack, 0.0), axis=0) / np.maximum(counts, 1.0) ** 2,
            0.0,
        )
    coverage = counts >= 1.0

    # Contamination flags: an exposure whose clipped-pixel fraction among
    # its finite pixels exceeds the configured bound is flagged
    # transient-contaminated (section 3.4: flag, never hide).
    contamination: list[str] = []
    for i, e in enumerate(exposures):
        exp_finite = finite[i]
        n_finite = int(exp_finite.sum())
        if n_finite == 0:
            contamination.append(e.exposure_id)
            continue
        n_clipped = int((~retained[i] & exp_finite).sum())
        if n_clipped / n_finite > cfg.contamination_fraction:
            contamination.append(e.exposure_id)

    psf_sigmas = [e.psf_sigma_pix for e in exposures if e.psf_sigma_pix is not None]
    psf_sigma = float(np.mean(psf_sigmas)) if psf_sigmas else config.psf.reference_sigma_pix

    epochs = tuple(sorted(float(e.mjd_tdb) for e in exposures))

    if n == 1:
        e = exposures[0]
        return ReferenceProduct(
            data=np.array(e.data, dtype=float),
            variance=np.array(e.variance, dtype=float),
            coverage_mask=np.isfinite(e.data),
            psf_sigma_pix=psf_sigma,
            epochs=epochs,
            contamination_flags=tuple(contamination),
            quality_flags=("SINGLE_EPOCH_REFERENCE",),
            n_exposures=1,
            wcs=e.wcs,
        )

    return ReferenceProduct(
        data=data,
        variance=variance,
        coverage_mask=coverage,
        psf_sigma_pix=psf_sigma,
        epochs=epochs,
        contamination_flags=tuple(contamination),
        quality_flags=(),
        n_exposures=n,
        wcs=exposures[0].wcs,
    )