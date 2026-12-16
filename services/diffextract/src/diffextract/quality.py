"""Quality flags and the status-downgrade policy (R6).

Flags per parent section 3.4 failure modes: SATURATED (saturated pixel
in the measured region, from image data or header), BAD_ASTROMETRY
(registration residual above threshold or WCS invalid), PSF_MISMATCH
(kernel width ratio outside configured bounds), and PERSISTENCE/GHOST
stubs - real cosmic-ray/persistence/ghost masks come from upstream
calibration in production; the scaffold accepts optional masks and
flags overlap (TODO.md).

Policy (R6): quality flags LOWER the measurement status per the
configured ``quality.status_policy`` map and NEVER raise it - a bad
measurement is never silently converted into a good one. Severity
order (weakest to strongest downgrade): MEASURED < NON_DETECTION <
MASKED < SATURATED < UNAVAILABLE; UNKNOWN sits at NON_DETECTION level.
The strongest mapped status among active flags wins.
"""

from __future__ import annotations

import numpy as np

from diffextract.config import DiffExtractConfig
from diffextract.models import Candidate, MeasurementStatus, QualityFlags

#: Severity ranks for the downgrade-only policy.
STATUS_RANK: dict[str, int] = {
    "MEASURED": 0,
    "NON_DETECTION": 1,
    "UNKNOWN": 1,
    "MASKED": 2,
    "SATURATED": 3,
    "UNAVAILABLE": 4,
}

FLAG_ORDER = ("saturated", "bad_astrometry", "psf_mismatch", "persistence", "ghost")


def disk_mask(shape: tuple[int, int], x: float, y: float, radius: float) -> np.ndarray:
    """Boolean disk centered at (x, y) (astropy 0-indexed pixel coords)."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    return (xx - x) ** 2 + (yy - y) ** 2 <= radius ** 2


def check_saturation(
    science_data: np.ndarray | None,
    reference_data: np.ndarray | None,
    region: np.ndarray,
    saturation_level: float,
) -> bool:
    """True when any pixel in ``region`` reaches the saturation level in
    the science OR the reference image (a saturated reference corrupts
    the difference too)."""
    for data in (science_data, reference_data):
        if data is None:
            continue
        vals = np.asarray(data)[region]
        if vals.size and np.nanmax(vals) >= saturation_level:
            return True
    return False


def check_psf_mismatch(sigma_science: float, sigma_reference: float, config: DiffExtractConfig) -> bool:
    """True when the PSF width ratio falls outside the configured bounds."""
    if sigma_reference <= 0.0:
        return True
    ratio = sigma_science / sigma_reference
    psf = config.psf
    return not (psf.width_ratio_min <= ratio <= psf.width_ratio_max)


def check_mask_overlap(mask: np.ndarray | None, region: np.ndarray) -> bool:
    """Stub overlap test for upstream persistence/ghost masks (R6)."""
    if mask is None:
        return False
    return bool(np.any(np.asarray(mask, dtype=bool) & region))


def evaluate(
    candidate: Candidate,
    science_data: np.ndarray | None,
    reference_data: np.ndarray | None,
    sigma_science: float,
    sigma_reference: float,
    config: DiffExtractConfig,
    bad_astrometry: bool = False,
    persistence_mask: np.ndarray | None = None,
    ghost_mask: np.ndarray | None = None,
) -> QualityFlags:
    """Evaluate all R6 flags for one candidate.

    The measured region is the union of the segment and the small
    aperture disk (a saturated core slightly outside the threshold
    segment still saturates the measurement).
    """
    region = candidate.segment_mask | disk_mask(
        science_data.shape if science_data is not None else candidate.segment_mask.shape,
        candidate.x_pix, candidate.y_pix, config.photometry.small_aperture_pix,
    )
    saturation_level = config.quality.saturation_level_adu
    return QualityFlags(
        saturated=check_saturation(science_data, reference_data, region, saturation_level),
        bad_astrometry=bad_astrometry,
        psf_mismatch=check_psf_mismatch(sigma_science, sigma_reference, config),
        persistence=check_mask_overlap(persistence_mask, region),
        ghost=check_mask_overlap(ghost_mask, region),
    )


def apply_policy(
    flags: QualityFlags,
    base_status: MeasurementStatus,
    config: DiffExtractConfig,
) -> tuple[MeasurementStatus, str | None]:
    """Downgrade-only status policy (R6). Returns (status, reason)."""
    status = base_status
    reason: str | None = None
    best_rank = STATUS_RANK.get(base_status.name, 0)
    for flag in FLAG_ORDER:
        if not getattr(flags, flag):
            continue
        mapped_name = config.quality.status_policy[flag]
        mapped = MeasurementStatus(mapped_name)
        rank = STATUS_RANK.get(mapped_name, 0)
        if rank > best_rank:
            best_rank = rank
            status = mapped
            reason = f"{flag.upper()} -> {mapped_name} (R6 downgrade policy)"
    return status, reason