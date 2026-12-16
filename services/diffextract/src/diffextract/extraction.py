"""Source detection on the difference image (R4).

Detects POSITIVE and NEGATIVE residuals (section 3.5 point 3: both are
retained and remain distinct), using photutils ``detect_sources`` on
the S/N map (difference / sqrt(variance)) at the configured threshold,
with ``deblend_sources`` for blends and a multi-scale detection bank as
a simplified matched filter for faint/extended sources.

Simplification (documented, TODO gap): a true matched filter convolves
with the PSF template and normalizes by template energy; the scaffold
approximates it with a bank of Gaussian-smoothing scales. Candidates
from all scales and both polarities are merged within
``merge_radius_pix``, keeping the highest peak S/N per position.

The detection threshold is nominal S/N - a feature, not a tuned result
(section 3.5 point 6): production thresholds are derived from measured
false-positive populations and injection-recovery per
detector/filter/reference version; test_injection_recovery.py exercises
the scaffold's nominal setting.
"""

from __future__ import annotations

import numpy as np
from photutils.segmentation import SourceCatalog, deblend_sources, detect_sources
from scipy import ndimage

from diffextract.config import DiffExtractConfig
from diffextract.models import Candidate, DifferenceProduct


def sn_map(diff: DifferenceProduct) -> np.ndarray:
    """S/N map: difference / sqrt(variance), zeroed on masked/zero-var
    pixels (masked pixels must never contribute a detection)."""
    var = np.maximum(diff.variance, 0.0)
    valid = (var > 0.0) & ~diff.mask & np.isfinite(diff.data)
    with np.errstate(divide="ignore", invalid="ignore"):
        sn = np.where(valid, diff.data / np.sqrt(np.where(valid, var, 1.0)), 0.0)
    return sn


def _detect_pass(sn: np.ndarray, sigma: float, polarity: int, config: DiffExtractConfig):
    """One (scale, polarity) detection pass -> (segmentation map, catalog).

    Detection, deblending AND the catalog all run on the polarity-flipped
    S/N map (``sn * polarity``): building the catalog on the unflipped
    map gives negative-polarity segments negative centroid weights and
    NaN centroids (fix found by smoke test). The catalog map is the
    UNSMOOTHED flipped map so centroids stay accurate; only the
    detection input is smoothed for the multi-scale bank.
    """
    img = sn * polarity
    detect_img = ndimage.gaussian_filter(img, sigma) if sigma > 0.0 else img
    segm = detect_sources(
        detect_img,
        threshold=config.detection.snr_threshold,
        n_pixels=config.detection.min_npixels,
    )
    if segm is None or segm.n_labels == 0:
        return None, None
    segm = deblend_sources(
        img,  # deblend on the unsmoothed, polarity-flipped S/N map
        segm,
        n_pixels=config.detection.min_npixels,
        nlevels=config.detection.deblend_nlevels,
    )
    return segm, SourceCatalog(img, segm)


def extract(diff: DifferenceProduct, config: DiffExtractConfig) -> tuple[list[Candidate], np.ndarray]:
    """Extract candidates from the difference product.

    Returns (candidates, sn_map). Candidates carry polarity, peak S/N,
    the segment mask and the pixel-space position covariance. Sky
    positions come from the difference WCS (the aligned/reference grid).
    Raises ValueError when the difference has no usable WCS (the engine
    treats that as a region rejection - sky positions are mandatory in
    section 4.3).
    """
    if diff.wcs is None:
        raise ValueError("difference product has no WCS; sky positions cannot be assigned")

    sn = sn_map(diff)
    cfg = config.detection
    raw: list[Candidate] = []

    passes: list[tuple[float, int]] = [(0.0, +1)]
    if cfg.detect_negative:
        passes.append((0.0, -1))
    for sigma in cfg.multi_scale_sigs:
        passes.append((float(sigma), +1))
        if cfg.detect_negative:
            passes.append((float(sigma), -1))

    for sigma, polarity in passes:
        segm, cat = _detect_pass(sn, sigma, polarity, config)
        if cat is None:
            continue
        # photutils 3.x: SegmentationImage.labels is the 1-D array of unique
        # label values; the 2-D label map is .data (fix found by smoke test).
        labels = np.asarray(segm.data)
        for i in range(cat.n_labels):
            label = i + 1
            seg_mask = labels == label
            area = int(seg_mask.sum())
            if area < cfg.min_npixels or area > cfg.max_npixels:
                continue
            centroid = np.asarray(cat.centroid)[i]
            x, y = float(centroid[0]), float(centroid[1])
            seg_snr = sn[seg_mask] * polarity
            peak = float(np.max(seg_snr)) if seg_snr.size else 0.0
            if peak < cfg.snr_threshold:
                continue
            cov = np.asarray(cat.covariance)[i]  # (2, 2) pixel^2
            sky = diff.wcs.pixel_to_world(x, y)
            raw.append(
                Candidate(
                    x_pix=x,
                    y_pix=y,
                    ra_deg=float(sky.ra.deg),
                    dec_deg=float(sky.dec.deg),
                    polarity=polarity,
                    snr=peak,
                    segment_label=label,
                    segment_mask=seg_mask,
                    covariance_pix2=(float(cov[0, 0]), float(cov[0, 1]), float(cov[1, 1])),
                )
            )

    # Merge across scales/polarities: highest peak S/N first; drop a
    # candidate when an accepted same-polarity candidate is within the
    # merge radius (different polarities at one position are distinct
    # measurements and both survive).
    raw.sort(key=lambda c: (-c.snr, c.y_pix, c.x_pix))
    merged: list[Candidate] = []
    for cand in raw:
        duplicate = any(
            m.polarity == cand.polarity
            and (m.x_pix - cand.x_pix) ** 2 + (m.y_pix - cand.y_pix) ** 2
            <= cfg.merge_radius_pix**2
            for m in merged
        )
        if not duplicate:
            merged.append(cand)

    # Deterministic emission order: polarity, then y, then x.
    merged.sort(key=lambda c: (-c.polarity, c.y_pix, c.x_pix))
    return merged, sn