"""Preprocessing (parent §3.8 item 1, scope D3).

Retains raw time/flux/err/TIMECORR/QUALITY (never silently zero-filled, §4.1),
normalizes per sector, flattens with a window >= 5x the maximum trial
duration, removes outliers only outside candidate transit masks, and stitches
sectors without hiding offsets. Every transformation is recorded in a
replayable structure.
"""

from __future__ import annotations

import numpy as np

from .config import PreprocessingConfig
from .models import LightCurve, PreprocessedLightCurve

_CADENCE_DAYS = 86400.0


def _running_median(x: np.ndarray, window: int) -> np.ndarray:
    """Centered running median with edge padding (window forced odd)."""
    n = x.size
    if n == 0:
        return x.copy()
    if window <= 1 or n < window:
        return np.full(n, float(np.median(x)))
    if window % 2 == 0:
        window += 1
    half = window // 2
    padded = np.concatenate(
        [np.full(half, x[0], dtype=float), x.astype(float), np.full(window - 1 - half, x[-1], dtype=float)]
    )
    windows = np.lib.stride_tricks.sliding_window_view(padded, window)[:n]
    return np.median(windows, axis=1)


def normalize_per_sector(lc: LightCurve) -> tuple[np.ndarray, list[float]]:
    """Divide flux by the per-sector median; return (normalized flux, offsets).

    The offsets are RETAINED (stitching must not hide them, §3.8 item 1)."""
    flux = lc.flux.astype(float).copy()
    if flux.size == 0:
        return flux, []
    med = float(np.median(flux))
    offset = med if med != 0.0 else 1.0
    return flux / offset, [med]


def flatten(flux: np.ndarray, window_samples: int) -> tuple[np.ndarray, int]:
    """Divide by the running median (window >= 5x max trial duration)."""
    window = window_samples if window_samples % 2 == 1 else window_samples + 1
    window = max(window, 3)
    model = _running_median(flux, window)
    with np.errstate(divide="ignore", invalid="ignore"):
        flat = np.where(model != 0.0, flux / model, flux)
    return flat, int(window)


def outlier_mask(
    flux: np.ndarray, sigma: float, transit_mask: np.ndarray | None = None
) -> np.ndarray:
    """Robust (MAD-based) sigma clip. Points inside ``transit_mask`` are
    NEVER flagged (§3.8: remove outliers only OUTSIDE candidate transit
    masks - a real transit is signal, not an outlier)."""
    if flux.size == 0:
        return np.zeros(0, dtype=bool)
    med = float(np.median(flux))
    robust_sigma = 1.4826 * float(np.median(np.abs(flux - med)))
    if robust_sigma <= 0.0:
        robust_sigma = float(np.std(flux)) or 1.0
    is_out = np.abs(flux - med) > sigma * robust_sigma
    if transit_mask is not None:
        is_out = is_out & ~np.asarray(transit_mask, dtype=bool)
    return is_out


def flatten_window_samples(
    max_trial_duration_days: float, cadence_seconds: float, min_factor: int
) -> int:
    """Window (in samples) >= min_factor x max trial duration (§3.8 item 1)."""
    cadence_days = cadence_seconds / _CADENCE_DAYS
    if cadence_days <= 0:
        return max(min_factor, 3)
    return int(np.ceil(min_factor * max_trial_duration_days / cadence_days))


def preprocess(
    lc: LightCurve,
    config: PreprocessingConfig,
    max_trial_duration_days: float,
    transit_mask: np.ndarray | None = None,
    remove_outliers: bool = True,
) -> PreprocessedLightCurve:
    """Full preprocessing chain; returns a replayable PreprocessedLightCurve.

    ``transit_mask`` (when supplied, e.g. from a prior BLS pass) protects
    candidate transit points from outlier removal. ``remove_outliers=False``
    skips clipping entirely (detection pass: deep eclipses must survive until
    a transit mask exists - §3.8 item 1 removes outliers only OUTSIDE
    candidate transit masks)."""
    raw_flux = lc.flux.astype(float).copy()
    raw_time = lc.time.astype(float).copy()
    raw_err = lc.flux_err.astype(float).copy()

    if config.normalize_per_sector:
        flux, offsets = normalize_per_sector(lc)
    else:
        flux = lc.flux.astype(float).copy()
        offsets = [float(np.median(flux))] if flux.size else []

    # Keep the error in the SAME units as the flux. normalize_per_sector divides
    # the flux by its median; the raw error (e.g. TESS PDCSAP_FLUX_ERR in e/s)
    # must be divided by that same scale, or depth_snr is computed as
    # (normalized depth) / (raw-unit error) and collapses to ~0 on real data.
    # Found by the first real MAST light-curve run (TIC 261136679, Sector 1).
    if config.normalize_per_sector:
        _err_scale = offsets[0] if (offsets and offsets[0] != 0.0) else 1.0
        err = raw_err / _err_scale
    else:
        err = raw_err

    window = flatten_window_samples(
        max_trial_duration_days, lc.cadence_seconds, config.flatten_window_min_factor
    )
    flat, window_used = flatten(flux, window)

    if remove_outliers:
        is_out = outlier_mask(flat, config.outlier_sigma, transit_mask=transit_mask)
    else:
        is_out = np.zeros(flat.size, dtype=bool)
    keep = ~is_out
    n_removed = int(is_out.sum())

    time = raw_time[keep]
    flux_clean = flat[keep]
    err_clean = err[keep]
    quality = lc.quality[keep] if lc.quality is not None else None
    timecorr = lc.timecorr[keep] if lc.timecorr is not None else None

    replay = {
        "steps": [
            "retain_raw",
            "normalize_per_sector" if config.normalize_per_sector else "skip_normalize",
            f"flatten(window={window_used})",
            f"remove_outliers(sigma={config.outlier_sigma}, removed={n_removed})",
        ],
        "flatten_window_samples": window_used,
        "outliers_removed": n_removed,
        "sector_offsets": offsets,
        "n_input_points": int(raw_time.size),
        "n_output_points": int(time.size),
        "cadence_seconds": lc.cadence_seconds,
        "max_trial_duration_days": max_trial_duration_days,
    }

    return PreprocessedLightCurve(
        time=time,
        flux=flux_clean,
        flux_err=err_clean,
        quality=quality,
        timecorr=timecorr,
        raw_flux=raw_flux[keep],
        raw_flux_err=raw_err[keep],
        kept_indices=np.flatnonzero(keep),
        photometry_source=lc.photometry_source,
        sector_offsets=offsets,
        flatten_window_samples=window_used,
        outliers_removed=n_removed,
        replay_record=replay,
        target_id=lc.target_id,
        mission=lc.mission,
        author=lc.author,
        sector=lc.sector,
        cadence_seconds=lc.cadence_seconds,
    )


def stitch_sectors(sector_lcs: list[LightCurve]) -> tuple[LightCurve, list[float]]:
    """Concatenate per-sector light curves; RETAIN each sector's median
    offset rather than hiding it (§3.8 item 1: stitch without hiding offsets).

    Returns the stitched LightCurve plus the list of per-sector offsets."""
    if not sector_lcs:
        raise ValueError("stitch_sectors: no sectors supplied")
    if len(sector_lcs) == 1:
        lc = sector_lcs[0]
        return lc, [float(np.median(lc.flux))]

    times = np.concatenate([s.time for s in sector_lcs])
    fluxes = np.concatenate([s.flux for s in sector_lcs])
    errs = np.concatenate([s.flux_err for s in sector_lcs])
    offsets: list[float] = []
    for s in sector_lcs:
        med = float(np.median(s.flux))
        offsets.append(med)
        # normalize each sector to ~1 before stitching, but KEEP the offset
    normalized = np.concatenate(
        [s.flux / (o if o != 0 else 1.0) for s, o in zip(sector_lcs, offsets)]
    )
    order = np.argsort(times)
    stitched = LightCurve(
        time=times[order],
        flux=normalized[order],
        flux_err=errs[order],
        quality=(
            np.concatenate([s.quality for s in sector_lcs])[order]
            if all(s.quality is not None for s in sector_lcs)
            else None
        ),
        photometry_source=sector_lcs[0].photometry_source,
        target_id=sector_lcs[0].target_id,
        mission=sector_lcs[0].mission,
        author=sector_lcs[0].author,
        sector=None,  # multi-sector
        cadence_seconds=sector_lcs[0].cadence_seconds,
    )
    return stitched, offsets