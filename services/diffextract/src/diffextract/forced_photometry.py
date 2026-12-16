"""Forced aperture photometry at given positions (R5, light curves /
re-measurement).

Mirrors photometry.py's error model: annulus background, aperture flux
with variance propagation ``err = sqrt(sum(var_ap) + (A_ap/A_bg)^2 *
sum(var_bg))``, and the same limiting-flux formula (documented
background-limited approximation). Non-detections are distinct states:
NON_DETECTION with ``is_upper_limit=True`` and null flux, never a zero
flux (section 3.5 point 3). Saturation and bad astrometry downgrade the
status through the same R6 policy - never upgraded.

Inputs are pixel positions (x, y); sky positions (ra_deg, dec_deg) are
populated on each ForcedResult when a WCS is provided. Forced
photometry persistence into a light-curve table is deferred (TODO).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from astropy.wcs import WCS
from photutils.aperture import CircularAperture, CircularAnnulus, aperture_photometry

from diffextract.config import DiffExtractConfig
from diffextract.models import ForcedResult, MeasurementStatus, QualityFlags
from diffextract.quality import apply_policy, check_saturation, disk_mask


def _local_background(
    data: np.ndarray, variance: np.ndarray, x: float, y: float,
    config: DiffExtractConfig,
) -> tuple[float, float, float, float]:
    """Annulus background at (x, y): (bg_mean, bg_sigma_robust, var_bg_sum, bg_area).

    Same formulas as photometry._annulus_background (mirrored here so
    forced measurements do not need a DifferenceProduct scaffold).
    """
    phot = config.photometry
    ann = CircularAnnulus((x, y), r_in=phot.bg_inner_pix, r_out=phot.bg_outer_pix)
    bg_sum = float(np.asarray(aperture_photometry(data, ann)["aperture_sum"])[0])
    area = float(ann.area)
    bg_mean = bg_sum / area

    h, w = data.shape
    yy, xx = np.mgrid[0:h, 0:w]
    r2 = (xx - x) ** 2 + (yy - y) ** 2
    ring = (r2 >= phot.bg_inner_pix ** 2) & (r2 <= phot.bg_outer_pix ** 2)
    pixels = np.asarray(data)[ring]
    pixels = pixels[np.isfinite(pixels)]
    if pixels.size < 8:
        bg_sigma = float(np.std(pixels)) if pixels.size else 1.0
    else:
        med = float(np.median(pixels))
        bg_sigma = 1.4826 * float(np.median(np.abs(pixels - med)))

    var_bg_sum = float(np.asarray(aperture_photometry(variance, ann)["aperture_sum"])[0])
    return bg_mean, max(bg_sigma, 1e-12), var_bg_sum, area


def forced_measure(
    data: np.ndarray,
    variance: np.ndarray,
    positions: Sequence[tuple[float, float]],
    config: DiffExtractConfig,
    *,
    wcs: WCS | None = None,
    science_data: np.ndarray | None = None,
    saturation_level: float | None = None,
    bad_astrometry: bool = False,
) -> list[ForcedResult]:
    """Measure the small-aperture flux at each (x_pix, y_pix) position.

    Status per position:
    - UNAVAILABLE: position outside the image bounds.
    - MASKED: non-finite data or non-positive variance at the position.
    - SATURATED / UNAVAILABLE / MASKED: via the R6 downgrade policy when
      a saturated pixel or bad astrometry is present.
    - NON_DETECTION: measured S/N below ``detection.snr_threshold`` or
      non-positive flux -> is_upper_limit=True, null flux, limiting
      flux reported.
    - MEASURED: otherwise, with flux, error, S/N and limiting flux.
    """
    phot = config.photometry
    data = np.asarray(data, dtype=float)
    variance = np.asarray(variance, dtype=float)
    if data.shape != variance.shape:
        raise ValueError(f"data shape {data.shape} != variance shape {variance.shape}")
    h, w = data.shape
    sat_level = (
        saturation_level if saturation_level is not None else config.quality.saturation_level_adu
    )
    r_small = phot.small_aperture_pix

    results: list[ForcedResult] = []
    for pos in positions:
        x, y = float(pos[0]), float(pos[1])
        ra: float | None = None
        dec: float | None = None
        if wcs is not None:
            try:
                sky = wcs.pixel_to_world(x, y)
                ra, dec = float(sky.ra.deg), float(sky.dec.deg)
            except Exception:
                ra, dec = None, None

        if not (0.0 <= x < w and 0.0 <= y < h):
            results.append(ForcedResult(
                x_pix=x, y_pix=y, flux_adu=None, flux_err_adu=None, flux_njy=None,
                snr=None, is_upper_limit=True, limiting_flux_njy_5sigma=None,
                measurement_status=MeasurementStatus.UNAVAILABLE,
                quality_flags=("OUT_OF_BOUNDS",), ra_deg=ra, dec_deg=dec,
            ))
            continue

        yi, xi = int(round(y)), int(round(x))
        if not np.isfinite(data[yi, xi]) or not np.isfinite(variance[yi, xi]) or variance[yi, xi] <= 0.0:
            results.append(ForcedResult(
                x_pix=x, y_pix=y, flux_adu=None, flux_err_adu=None, flux_njy=None,
                snr=None, is_upper_limit=True, limiting_flux_njy_5sigma=None,
                measurement_status=MeasurementStatus.MASKED,
                quality_flags=("MASKED_PIXEL",), ra_deg=ra, dec_deg=dec,
            ))
            continue

        bg_mean, bg_sigma, var_bg_sum, bg_area = _local_background(data, variance, x, y, config)
        ap = CircularAperture((x, y), r=r_small)
        flux = (
            float(np.asarray(aperture_photometry(data, ap)["aperture_sum"])[0])
            - bg_mean * float(ap.area)
        )
        var_ap = float(np.asarray(aperture_photometry(variance, ap)["aperture_sum"])[0])
        err = math.sqrt(max(var_ap, 0.0) + (float(ap.area) / bg_area) ** 2 * max(var_bg_sum, 0.0))
        err = max(err, 1e-12)
        snr = flux / err

        limiting_flux_njy = (
            bg_sigma * phot.limiting_sigma * math.sqrt(math.pi * r_small ** 2) * phot.adu_to_njy
        )

        region = disk_mask(data.shape, x, y, r_small)
        saturated = check_saturation(
            science_data if science_data is not None else data, None, region, sat_level
        )
        flags = QualityFlags(saturated=saturated, bad_astrometry=bad_astrometry)

        detected = bool(snr >= config.detection.snr_threshold and flux > 0.0)
        base = MeasurementStatus.MEASURED if detected else MeasurementStatus.NON_DETECTION
        status, _reason = apply_policy(flags, base, config)

        if status is MeasurementStatus.NON_DETECTION:
            results.append(ForcedResult(
                x_pix=x, y_pix=y, flux_adu=None, flux_err_adu=None, flux_njy=None,
                snr=float(snr), is_upper_limit=True,
                limiting_flux_njy_5sigma=float(limiting_flux_njy),
                measurement_status=status, quality_flags=flags.active(),
                ra_deg=ra, dec_deg=dec,
            ))
        else:
            results.append(ForcedResult(
                x_pix=x, y_pix=y, flux_adu=float(flux), flux_err_adu=float(err),
                flux_njy=float(flux * phot.adu_to_njy), snr=float(snr),
                is_upper_limit=False,
                limiting_flux_njy_5sigma=float(limiting_flux_njy),
                measurement_status=status, quality_flags=flags.active(),
                ra_deg=ra, dec_deg=dec,
            ))
    return results
