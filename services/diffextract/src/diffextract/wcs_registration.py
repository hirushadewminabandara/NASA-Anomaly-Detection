"""WCS-based registration of science to reference (R2).

The scaffold aligns with a WCS-derived pixel offset plus a scipy
spline shift - NOT distortion-aware reprojection (the parent names
distortion-aware WCS registration to Gaia; the simplification and its
TODO gap are recorded in README.md and TODO.md). The alignment
algorithm version is pinned in config and recorded in every
AlignmentReport.

Failure policy (R2): a structurally invalid WCS raises RegistrationError
or - when the engine has already decided to flag rather than reject -
produces an AlignmentReport with ``bad_astrometry=True`` and the reason.
The engine rejects the region (no sky positions exist without a WCS) or
flags detections BAD_ASTROMETRY per the configured policy; a bad
measurement is never silently converted into a good one (R6).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from astropy.wcs import WCS
from scipy import ndimage

from diffextract.config import DiffExtractConfig
from diffextract.models import AlignmentReport, ExposureInput, RegistrationError

VALID_CTYPES = ("RA---TAN", "DEC--TAN")

#: Sub-pixel tolerance: offsets at or below this are treated as zero and
#: no shift is applied (documented; avoids jitter from float noise).
SHIFT_TOLERANCE_PIX = 0.5


@dataclass(frozen=True)
class AlignedScience:
    """Science pixels after registration, plus the report describing it."""

    data: np.ndarray
    variance: np.ndarray
    mask: np.ndarray
    report: AlignmentReport


def build_wcs(header) -> WCS:
    """Build a WCS from a FITS header, raising RegistrationError on
    structural failure (unparseable projection, missing keywords)."""
    try:
        wcs = WCS(header, fix=True)
    except Exception as exc:  # astropy raises several WCS-specific errors
        raise RegistrationError(f"WCS could not be built from header: {exc}") from exc
    return wcs


def validate_wcs(wcs: WCS | None) -> tuple[bool, str | None]:
    """Structural validation: TAN RA/Dec pair, finite non-zero CRVAL,
    non-zero finite CDELT, finite CRPIX. Returns (valid, reason)."""
    if wcs is None:
        return False, "no WCS object"
    try:
        ctype1 = str(wcs.wcs.ctype[0]).strip().upper()
        ctype2 = str(wcs.wcs.ctype[1]).strip().upper()
        crval = np.asarray(wcs.wcs.crval, dtype=float)
        cdelt = np.asarray(wcs.wcs.cdelt, dtype=float)
        crpix = np.asarray(wcs.wcs.crpix, dtype=float)
    except Exception as exc:
        return False, f"WCS keywords unreadable: {exc}"
    if ctype1 not in VALID_CTYPES or ctype2 not in VALID_CTYPES:
        return False, f"unsupported CTYPE pair ({ctype1!r}, {ctype2!r}); scaffold requires {VALID_CTYPES}"
    if not np.all(np.isfinite(crval)) or not np.all(np.isfinite(crpix)):
        return False, "CRVAL/CRPIX must be finite"
    if not np.all(np.isfinite(cdelt)) or np.any(cdelt == 0.0):
        return False, "CDELT must be finite and non-zero"
    return True, None


def pixel_scale_arcsec(wcs: WCS) -> float:
    """Tangent-plane pixel scale in arcsec/pix (geometric mean of |CDELT|)."""
    cdelt = np.asarray(wcs.wcs.cdelt, dtype=float)
    return float(math.sqrt(abs(cdelt[0] * cdelt[1])) * 3600.0)


def _center_offset_pix(science_wcs: WCS, reference_wcs: WCS, shape: tuple[int, int]) -> tuple[float, float]:
    """Where the reference image center lands in science pixels.

    offset = sci_pix - center means the same sky content sits at
    (center + offset) in the science array; aligning science to
    reference therefore shifts by -offset.
    """
    h, w = shape
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    ref_sky = reference_wcs.pixel_to_world(cx, cy)
    sci_pix = science_wcs.world_to_pixel(ref_sky)
    sx, sy = float(np.asarray(sci_pix)[0]), float(np.asarray(sci_pix)[1])
    return (sx - cx, sy - cy)


def align(
    science: ExposureInput,
    reference_wcs: WCS,
    config: DiffExtractConfig,
) -> AlignedScience:
    """Register ``science`` onto the reference grid.

    Raises RegistrationError when the science WCS is structurally invalid
    (the engine converts this into a region rejection with
    BAD_ASTROMETRY recorded). When the WCS is valid but the residual
    offset exceeds ``registration.max_residual_arcsec``, the report is
    flagged ``bad_astrometry`` and the region is rejected by the engine
    only if the offset also exceeds ``registration.max_shift_pix`` (an
    unshiftable offset).
    """
    cfg = config.registration
    scale = pixel_scale_arcsec(reference_wcs)

    sci_valid, sci_reason = validate_wcs(science.wcs)
    ref_valid, ref_reason = validate_wcs(reference_wcs)
    if not sci_valid:
        raise RegistrationError(f"science WCS invalid: {sci_reason}")
    if not ref_valid:
        raise RegistrationError(f"reference WCS invalid: {ref_reason}")

    assert science.wcs is not None  # validated above
    h, w = science.data.shape
    off_x, off_y = _center_offset_pix(science.wcs, reference_wcs, (h, w))
    input_offsets_arcsec = (off_x * scale, off_y * scale)
    input_offsets_pix = (off_x, off_y)

    magnitude_pix = math.hypot(off_x, off_y)

    data, variance, mask = science.data, science.variance, science.mask
    shifted = False
    bad = False
    reason: str | None = None

    if magnitude_pix <= SHIFT_TOLERANCE_PIX:
        # Aligned within the sub-pixel tolerance: no shift applied; the
        # residual IS the (tiny) input offset.
        residual_pix = (off_x, off_y)
    elif magnitude_pix > cfg.max_shift_pix:
        # Offset too large for the scaffold's shift-based alignment:
        # flag BAD_ASTROMETRY; the engine rejects the region (sky
        # positions after an uncorrected shift would be wrong).
        residual_pix = (off_x, off_y)
        bad = True
        reason = (
            f"registration offset {magnitude_pix:.3f} pix exceeds "
            f"max_shift_pix {cfg.max_shift_pix}; region rejected"
        )
    else:
        # Shift science by -offset so reference content lands on the
        # reference grid. Cubic spline for data, linear for variance,
        # nearest edge mode (documented simplification - real products
        # resample through the WCS; the scaffold does not measure
        # pixel-content vs WCS-model disagreement: TODO gap).
        data = ndimage.shift(science.data, shift=(-off_y, -off_x), order=3, mode="nearest")
        variance = ndimage.shift(science.variance, shift=(-off_y, -off_x), order=1, mode="nearest")
        if science.mask is not None:
            mask = ndimage.shift(science.mask.astype(float), shift=(-off_y, -off_x),
                                 order=1, mode="nearest") > 0.5
        shifted = True
        # The offset is derived from the WCS model and corrected exactly
        # by the shift, so the model residual collapses to zero; a
        # nonzero residual can only arise from an unshiftable offset
        # (handled above).
        residual_pix = (0.0, 0.0)

    residual_arcsec = math.hypot(*residual_pix) * scale
    if not bad and residual_arcsec > cfg.max_residual_arcsec:
        bad = True
        reason = f"residual offset {residual_arcsec:.3f} arcsec exceeds max_residual_arcsec"

    if mask is None:
        mask = np.zeros((h, w), dtype=bool)
    elif mask.shape != (h, w):
        raise RegistrationError(f"science mask shape {mask.shape} != data shape {(h, w)}")

    report = AlignmentReport(
        science_wcs_valid=True,
        reference_wcs_valid=True,
        input_offsets_pix=input_offsets_pix,
        input_offsets_arcsec=input_offsets_arcsec,
        residual_offset_pix=residual_pix,
        residual_offset_arcsec=float(residual_arcsec),
        bad_astrometry=bad,
        shifted=shifted,
        reason=reason,
        algorithm_version=config.engine.registration_algorithm,
    )
    return AlignedScience(
        data=np.asarray(data, dtype=float),
        variance=np.asarray(variance, dtype=float),
        mask=np.asarray(mask, dtype=bool),
        report=report,
    )