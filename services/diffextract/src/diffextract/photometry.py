"""Multi-method photometry for extracted candidates (R5).

Methods, all measured on the DIFFERENCE image (the residual flux is
what a detection contributes):

- Aperture photometry at the configured radii with a local annulus
  background; errors propagate the variance plane plus the background
  annulus term: ``err = sqrt(sum(var_ap) + (A_ap/A_bg)^2 * sum(var_bg))``.
- Kron radius + Kron flux from the candidate's segmentation
  (photutils SourceCatalog).
- PSF photometry: isotropic Gaussian fit (amplitude, x0, y0; sigma
  fixed to the difference PSF width). Documented simplification: the
  real Roman PSF is asymmetric and position-dependent; the scaffold
  uses an isotropic Gaussian with sigma from config/exposure metadata
  (TODO.md).
- Curve-of-growth correction: the growth curve is computed over the
  aperture series; the correction factor (Kron flux / small-aperture
  flux) is applied to the small-aperture measurement and the full
  growth curve is kept in provenance.
- Limiting flux (5-sigma) from the local background annulus:
  ``limiting_sigma * bg_sigma * sqrt(pi * r_small^2)`` in ADU, converted
  to nJy (documented background-limited approximation).

Shape conventions (documented): ``a_arcsec``/``b_arcsec`` are 2x the
principal-axis Gaussian sigmas of the S/N-weighted segment profile
(2-sigma diameters, arcsec); ``theta_deg`` is the major-axis angle in
image coordinates (deg, from +x toward +y) - true sky position angle is
a TODO gap. ``r90_arcsec`` is the 90%-encircled-energy radius from the
curve of growth. ``trail_length_arcsec`` stays None (trail fitting is
deferred; section 3.5 point 5 is a TODO gap).

The primary method is KRON when a usable segmentation exists, else PSF
when the Gaussian fit converges, else the CoG-corrected small aperture.
Alternative measurements are always retained (section 3.5 point 3).
"""

from __future__ import annotations

import math

import numpy as np
from photutils.aperture import CircularAperture, CircularAnnulus, aperture_photometry
from photutils.profiles import CurveOfGrowth
from photutils.segmentation import SegmentationImage, SourceCatalog
from scipy.optimize import least_squares

from diffextract.config import DiffExtractConfig
from diffextract.models import (
    Candidate,
    DifferenceProduct,
    MeasurementStatus,
    PhotometryMethod,
    PhotometryResult,
    QualityFlags,
)
from diffextract.quality import apply_policy, disk_mask
from diffextract.wcs_registration import pixel_scale_arcsec

_LOG10_E_25 = 2.5 / math.log(10.0)


def _annulus_background(diff: DifferenceProduct, x: float, y: float, config: DiffExtractConfig):
    """Local background mean + robust sigma + annulus variance sum.

    The annulus ring is sampled numerically (version-independent); the
    robust sigma is MAD-based (1.4826 * median(|v - median|)).
    """
    phot = config.photometry
    ann = CircularAnnulus((x, y), r_in=phot.bg_inner_pix, r_out=phot.bg_outer_pix)
    result = aperture_photometry(diff.data, ann)
    bg_sum = float(np.asarray(result["aperture_sum"])[0])
    area = float(ann.area)
    bg_mean = bg_sum / area

    h, w = diff.data.shape
    yy, xx = np.mgrid[0:h, 0:w]
    r2 = (xx - x) ** 2 + (yy - y) ** 2
    ring = (r2 >= phot.bg_inner_pix**2) & (r2 <= phot.bg_outer_pix**2)
    pixels = np.asarray(diff.data)[ring]
    pixels = pixels[np.isfinite(pixels)]
    if pixels.size < 8:
        bg_sigma = float(np.std(pixels)) if pixels.size else 1.0
    else:
        med = float(np.median(pixels))
        bg_sigma = 1.4826 * float(np.median(np.abs(pixels - med)))

    var_result = aperture_photometry(diff.variance, ann)
    var_bg_sum = float(np.asarray(var_result["aperture_sum"])[0])
    return bg_mean, max(bg_sigma, 1e-12), var_bg_sum, area


def _aperture_series(diff: DifferenceProduct, x: float, y: float,
                     bg_mean: float, var_bg_sum: float, bg_area: float,
                     config: DiffExtractConfig):
    """Flux + error at each configured aperture radius."""
    phot = config.photometry
    out = []
    for r in phot.aperture_radii_pix:
        ap = CircularAperture((x, y), r=r)
        sums = aperture_photometry(diff.data, ap)
        flux = float(np.asarray(sums["aperture_sum"])[0]) - bg_mean * float(ap.area)
        var_sum = aperture_photometry(diff.variance, ap)
        var_ap = float(np.asarray(var_sum["aperture_sum"])[0])
        err = math.sqrt(max(var_ap, 0.0) + (float(ap.area) / bg_area) ** 2 * max(var_bg_sum, 0.0))
        out.append((float(r), flux, max(err, 1e-12)))
    return tuple(out)


def _psf_fit(diff: DifferenceProduct, x: float, y: float, sigma: float, bg_mean: float):
    """Isotropic Gaussian fit (amp, x0, y0); sigma fixed. Returns
    (flux_adu, flux_err_adu) or (None, None) when it does not converge."""
    h, w = diff.data.shape
    half = max(3, int(math.ceil(3.0 * sigma)))
    y0i, x0i = int(round(y)), int(round(x))
    ys, xs = slice(max(0, y0i - half), min(h, y0i + half + 1)), slice(max(0, x0i - half), min(w, x0i + half + 1))
    data = np.asarray(diff.data)[ys, xs] - bg_mean
    yy, xx = np.mgrid[ys, xs]
    if data.size < 9 or np.max(np.abs(data)) <= 0.0:
        return None, None
    # scipy's 'lm' solver requires a 1-D residual vector; the 2-D window
    # must be flattened (fix found by smoke test - the fit previously
    # never converged and the guard below silently returned None).
    xx_f = xx.ravel()
    yy_f = yy.ravel()
    data_f = data.ravel()

    def residual(p):
        amp, cx, cy = p
        return amp * np.exp(-(((xx_f - cx) ** 2 + (yy_f - cy) ** 2) / (2.0 * sigma**2))) - data_f

    peak = float(np.max(np.abs(data))) * (1.0 if data.mean() >= 0 else -1.0)
    try:
        sol = least_squares(residual, [peak, float(x), float(y)], method="lm", max_nfev=2000)
    except Exception:
        return None, None
    amp, cx, cy = sol.x
    flux = amp * 2.0 * math.pi * sigma**2
    # Parameter covariance from the Jacobian; propagate to the flux.
    try:
        J = sol.jac
        dof = max(len(data.ravel()) - 3, 1)
        s2 = 2.0 * sol.cost / dof
        cov = np.linalg.inv(J.T @ J) * s2
        err = abs(2.0 * math.pi * sigma**2) * math.sqrt(max(cov[0, 0], 0.0))
    except np.linalg.LinAlgError:
        err = None
    if not np.isfinite(flux):
        return None, None
    return float(flux), (float(err) if err is not None and np.isfinite(err) else None)


def _profile_shape(candidate: Candidate, sn: np.ndarray, scale_arcsec: float):
    """S/N-weighted segment profile moments -> (a_arcsec, b_arcsec, theta_deg)."""
    mask = candidate.segment_mask
    w = np.clip(sn[mask] * candidate.polarity, 0.0, None)
    total = float(w.sum())
    if total <= 0.0 or not mask.any():
        return None, None, None
    yy, xx = np.mgrid[0 : sn.shape[0], 0 : sn.shape[1]]
    xs = xx[mask].astype(float)
    ys = yy[mask].astype(float)
    x0 = float((w * xs).sum() / total)
    y0 = float((w * ys).sum() / total)
    dx, dy = xs - x0, ys - y0
    cxx = float((w * dx * dx).sum() / total)
    cxy = float((w * dx * dy).sum() / total)
    cyy = float((w * dy * dy).sum() / total)
    mat = np.array([[cxx, cxy], [cxy, cyy]])
    evals, evecs = np.linalg.eigh(mat)
    order = np.argsort(evals)[::-1]
    evals = np.clip(evals[order], 0.0, None)
    evec = evecs[:, order[0]]
    a = 2.0 * math.sqrt(float(evals[0])) * scale_arcsec
    b = 2.0 * math.sqrt(float(evals[1])) * scale_arcsec
    theta = math.degrees(math.atan2(float(evec[1]), float(evec[0])))
    return a, b, theta


def measure(
    candidate: Candidate,
    diff: DifferenceProduct,
    sn: np.ndarray,
    config: DiffExtractConfig,
    quality_flags: QualityFlags | None = None,
) -> PhotometryResult:
    """Full R5 measurement for one candidate. Status starts at MEASURED
    and is downgraded by the quality policy (never upgraded)."""
    if diff.wcs is None:
        raise ValueError("difference product has no WCS; photometry needs the aligned grid")
    scale = pixel_scale_arcsec(diff.wcs)
    phot = config.photometry
    flags = quality_flags or QualityFlags()
    x, y = candidate.x_pix, candidate.y_pix

    bg_mean, bg_sigma, var_bg_sum, bg_area = _annulus_background(diff, x, y, config)
    series = _aperture_series(diff, x, y, bg_mean, var_bg_sum, bg_area, config)

    # Kron from the candidate segmentation. photutils 3.x requires a
    # SegmentationImage object (not a raw label array) - fix found by
    # smoke test. The guard below covers only unmeasurable Kron values
    # (NaN / non-positive), never API contract violations: those must
    # surface as hard errors in tests, not silently degrade the method.
    labels = candidate.segment_mask.astype(int)
    kron_radius_pix: float | None = None
    kron_flux: float | None = None
    kron_err: float | None = None
    cat = SourceCatalog(diff.data, SegmentationImage(labels))
    if cat.n_labels >= 1:
        kr = float(np.asarray(cat.kron_radius)[0])
        kf = float(np.asarray(cat.kron_flux)[0])
        if np.isfinite(kr) and kr > 0.0 and np.isfinite(kf):
            kron_radius_pix, kron_flux = kr, kf

    # PSF fit (alternative measurement, always attempted).
    psf_flux, psf_err = _psf_fit(diff, x, y, diff.psf_sigma_pix, bg_mean)

    # Curve of growth on the polarity-corrected difference.
    cog_data = np.asarray(diff.data) * candidate.polarity
    radii = sorted({r for (r, _, _) in series} | {kron_radius_pix or phot.small_aperture_pix})
    radii = [r for r in radii if r > 0.0]
    growth: tuple[tuple[float, float], ...] = ()
    r90_arcsec: float | None = None
    cog_applied = False
    small_flux: float | None = None
    small_err: float | None = None
    try:
        cog = CurveOfGrowth(cog_data, (x, y), radii)
        profile = np.asarray(cog.flux, dtype=float) if hasattr(cog, "flux") else np.asarray(cog.profile, dtype=float)
        growth = tuple((float(r), float(f)) for r, f in zip(np.asarray(cog.radii), profile))
        cog.normalize()
        r90_pix = float(cog.calc_radius_at_ee(0.90))
        if np.isfinite(r90_pix):
            r90_arcsec = r90_pix * scale
    except Exception:
        growth = ()
    for (r, f, e) in series:
        if abs(r - phot.small_aperture_pix) < 1e-9:
            small_flux, small_err = f, e
    # CoG correction: scale the small-aperture flux toward the total,
    # taken from the largest growth-curve radius (computed on the
    # polarity-corrected data, so it works for negative residuals too -
    # section 3.5 point 3). Documented approximation: the growth curve
    # only extends to the largest configured radius, so sources more
    # extended than that are under-corrected (README/TODO).
    total_est: float | None = growth[-1][1] if growth else None
    cog_factor: float | None = None
    if (
        total_est is not None
        and small_flux is not None
        and small_flux != 0.0
        and np.isfinite(total_est)
    ):
        target = float(total_est) * candidate.polarity
        if abs(target) > abs(small_flux):
            cog_factor = target / small_flux  # positive; |factor| >= 1
    cog_applied = cog_factor is not None

    # Primary flux: KRON > PSF > CoG-corrected small aperture.
    if kron_flux is not None and kron_err is None:
        # Kron error: nearest aperture-series error at >= kron radius
        # (documented approximation; the catalog does not expose a Kron
        # error in photutils 3.x).
        covering = [e for (r, _, e) in series if r >= (kron_radius_pix or 0.0)]
        kron_err = covering[0] if covering else (series[-1][2] if series else None)
    if kron_flux is not None:
        method = PhotometryMethod.KRON
        flux_adu, flux_err_adu = kron_flux, kron_err
    elif psf_flux is not None:
        method = PhotometryMethod.PSF
        flux_adu, flux_err_adu = psf_flux, psf_err
    else:
        method = PhotometryMethod.APERTURE
        if cog_applied and small_flux is not None and cog_factor is not None:
            small_flux = small_flux * cog_factor
            if small_err is not None:
                small_err = small_err * abs(cog_factor)
        flux_adu, flux_err_adu = small_flux, small_err
    if flux_adu is None:
        flux_adu, flux_err_adu = 0.0, None

    flux_njy = flux_adu * phot.adu_to_njy
    flux_err_njy = flux_err_adu * phot.adu_to_njy if flux_err_adu is not None else None
    snr = (flux_adu / flux_err_adu) if (flux_err_adu and flux_err_adu > 0.0) else None
    mag_ab: float | None = None
    mag_err_ab: float | None = None
    if flux_njy > 0.0:
        mag_ab = phot.zeropoint_ab - 2.5 * math.log10(flux_njy)
        if flux_err_njy is not None and flux_err_njy > 0.0:
            mag_err_ab = _LOG10_E_25 * flux_err_njy / flux_njy

    limiting_flux_adu = bg_sigma * phot.limiting_sigma * math.sqrt(math.pi * phot.small_aperture_pix**2)
    limiting_flux_njy = limiting_flux_adu * phot.adu_to_njy

    a_arcsec, b_arcsec, theta_deg = _profile_shape(candidate, sn, scale)
    kron_radius_arcsec = kron_radius_pix * scale if kron_radius_pix is not None else None

    status, reason = apply_policy(flags, MeasurementStatus.MEASURED, config)
    return PhotometryResult(
        method=method,
        flux_adu=float(flux_adu),
        flux_err_adu=float(flux_err_adu) if flux_err_adu is not None else None,
        flux_njy=float(flux_njy),
        flux_error_njy=float(flux_err_njy) if flux_err_njy is not None else None,
        mag_ab=mag_ab,
        mag_error_ab=mag_err_ab,
        snr=float(snr) if snr is not None else None,
        is_upper_limit=False,
        limiting_flux_njy_5sigma=float(limiting_flux_njy),
        measurement_status=status,
        kron_radius_pix=kron_radius_pix,
        kron_radius_arcsec=kron_radius_arcsec,
        r90_arcsec=r90_arcsec,
        shape_a_arcsec=a_arcsec,
        shape_b_arcsec=b_arcsec,
        shape_theta_deg=theta_deg,
        trail_length_arcsec=None,
        psf_fit_flux_adu=psf_flux,
        aperture_fluxes_adu=tuple(f for (_, f, _) in series),
        growth_curve=growth,
        cog_correction_applied=cog_applied,
        quality_flags=flags,
        measurement_status_reason=reason,
    )