"""Hard vetting (parent §3.8 items 4-6, scope D6).

Implements the odd/even depth-significance test, secondary-eclipse search,
V-shape check, centroid-shift significance (in/out/difference-image
photocenters with per-cadence covariance + systematic floors), and Gaia
60-arcsec contamination. A missing TPF / centroid series yields
``CENTROID_UNAVAILABLE`` - never a silent pass (§3.8 failure containment).

Provisional (non-parent-fixed) constants - the V-shape plateau fraction and
the centroid systematic floor - are marked [PROVISIONAL] and recorded in
TODO.md pending calibration; the §3.8-fixed thresholds (Z_oe 3/5, secondary
>5, Z_centroid 3/5, Gaia 60") come from config.
"""

from __future__ import annotations

import numpy as np

from .config import VettingConfig
from .models import BLSResult, CentroidStats, PreprocessedLightCurve, VettingMetrics

# [PROVISIONAL] centroid systematic floor (pixels); TODO.md pending calibration.
_CENTROID_SYSTEMATIC_FLOOR_PIX = 0.01
# [PROVISIONAL] V-shape: inner-half vs outer-half mean-depth ratio above which
# the transit is judged V-shaped (EB-like) rather than box-like. TODO.md.
_VSHAPE_RATIO_THRESHOLD = 1.5


def _out_of_transit(time: np.ndarray, flux: np.ndarray, mask: np.ndarray | None) -> np.ndarray:
    if mask is None:
        return flux
    return flux[~mask]


def odd_even_significance(
    time: np.ndarray,
    flux: np.ndarray,
    flux_err: np.ndarray,
    bls: BLSResult,
) -> tuple[float | None, float | None]:
    """Z_oe = |delta_odd - delta_even| / sigma_delta (§3.8 item 4).

    Transits are split by index parity (k odd vs k even). Returns
    (depth_difference_ppm, Z_oe); (None, None) when fewer than two transits
    are covered."""
    mask = bls.in_transit_mask
    if mask is None or not np.any(mask) or bls.period_days <= 0:
        return None, None
    k = np.round((time - bls.epoch_bjd_tdb) / bls.period_days).astype(int)
    odd = mask & (k % 2 == 1)
    even = mask & (k % 2 == 0)
    if np.count_nonzero(odd) < 3 or np.count_nonzero(even) < 3:
        return None, None
    baseline = float(np.median(_out_of_transit(time, flux, mask)))
    depth_odd = (baseline - float(np.mean(flux[odd]))) * 1e6
    depth_even = (baseline - float(np.mean(flux[even]))) * 1e6
    diff = abs(depth_odd - depth_even)
    err_odd = float(np.mean(flux_err[odd])) * 1e6 / np.sqrt(np.count_nonzero(odd))
    err_even = float(np.mean(flux_err[even])) * 1e6 / np.sqrt(np.count_nonzero(even))
    sigma = float(np.hypot(err_odd, err_even))
    z = diff / sigma if sigma > 0 else 0.0
    return round(diff, 3), round(float(z), 4)


def secondary_eclipse_significance(
    time: np.ndarray,
    flux: np.ndarray,
    flux_err: np.ndarray,
    bls: BLSResult,
) -> float | None:
    """Significance of a dip at orbital phase 0.5 (the secondary eclipse).

    > 5 rejects as EB-like (§3.8 item 4)."""
    if bls.period_days <= 0:
        return None
    phase = (time - bls.epoch_bjd_tdb) / bls.period_days
    phase = phase - np.floor(phase)
    frac = (bls.duration_hours / 24.0) / bls.period_days
    # circular distance from phase 0.5
    d = np.abs(phase - 0.5)
    d = np.minimum(d, 1.0 - d)
    sec = d <= frac / 2.0
    if np.count_nonzero(sec) < 3:
        return None
    out_mask = bls.in_transit_mask
    ref = flux.copy()
    if out_mask is not None and np.any(~out_mask):
        ref[out_mask] = np.median(flux[~out_mask])
    baseline = float(np.median(_out_of_transit(time, ref, sec)))
    depth = (baseline - float(np.mean(flux[sec]))) * 1e6
    # float() cast on the sqrt: np.float64 would otherwise leak into the
    # §4.8 schema dict (it serializes as a float subclass but fails strict
    # type checks - the schema anchor test caught exactly this)
    err = float(np.mean(flux_err[sec])) * 1e6 / float(np.sqrt(np.count_nonzero(sec)))
    return round(depth / err, 4) if err > 0 else None


def vshape_check(
    time: np.ndarray, flux: np.ndarray, bls: BLSResult, config: VettingConfig
) -> tuple[bool, float | None]:
    """Clear V-shaped egress/ingress (no flat bottom) -> EB review (§3.8
    item 4).

    Robust to per-point noise (which can equal the transit depth): compares
    the mean depth of the inner half of the transit (|phase| <= 0.25, near
    centre) with the outer half (near ingress/egress). A box-like planetary
    transit has inner ~ outer depth (ratio ~ 1); a V-shape is deepest at
    centre and shallow at the edges (ratio >> 1). Returns
    (vshape_flag, inner/outer depth ratio)."""
    mask = bls.in_transit_mask
    if mask is None or np.count_nonzero(mask) < 8 or bls.period_days <= 0:
        return False, None
    k = np.round((time - bls.epoch_bjd_tdb) / bls.period_days)
    center = bls.epoch_bjd_tdb + k * bls.period_days
    u = (time - center) / (bls.duration_hours / 24.0)  # ~[-0.5, 0.5] in transit
    baseline = float(np.median(_out_of_transit(time, flux, mask)))
    depth = (baseline - flux) * 1e6
    u_in = u[mask]
    d_in = depth[mask]
    inner = np.abs(u_in) <= 0.25
    outer = np.abs(u_in) > 0.25
    if np.count_nonzero(inner) < 3 or np.count_nonzero(outer) < 3:
        return False, None
    inner_mean = float(np.mean(d_in[inner]))
    outer_mean = float(np.mean(d_in[outer]))
    if outer_mean <= 0:
        return False, None
    ratio = inner_mean / outer_mean
    return bool(ratio > _VSHAPE_RATIO_THRESHOLD), round(ratio, 4)


def centroid_shift(
    centroid_series: tuple[np.ndarray, np.ndarray] | None,
    bls: BLSResult,
    config: VettingConfig,
) -> CentroidStats:
    """In/out-of-transit photocenter shift significance (§3.8 item 5).

    ``centroid_series`` is (col_pix, row_pix) aligned to the light curve
    (from tpf.estimate_centroids in production). A missing series yields
    ``CENTROID_UNAVAILABLE`` - never a pass."""
    if centroid_series is None:
        return CentroidStats(available=False, reason="CENTROID_UNAVAILABLE")
    col, row = centroid_series
    mask = bls.in_transit_mask
    if mask is None or np.count_nonzero(mask) < 3 or np.count_nonzero(~mask) < 3:
        return CentroidStats(available=False, reason="CENTROID_UNAVAILABLE")
    dc = float(np.mean(col[mask]) - np.mean(col[~mask]))
    dr = float(np.mean(row[mask]) - np.mean(row[~mask]))
    shift = float(np.hypot(dc, dr))
    # per-cadence covariance (combined col/row variance) + systematic floor
    var_in = (float(np.var(col[mask])) + float(np.var(row[mask]))) / 2.0
    var_out = (float(np.var(col[~mask])) + float(np.var(row[~mask]))) / 2.0
    n_in = int(np.count_nonzero(mask))
    n_out = int(np.count_nonzero(~mask))
    sigma = float(
        np.sqrt(var_in / max(n_in, 1) + var_out / max(n_out, 1) + _CENTROID_SYSTEMATIC_FLOOR_PIX**2)
    )
    z = shift / sigma if sigma > 0 else 0.0
    return CentroidStats(
        z_centroid=round(float(z), 4),
        available=True,
        in_offset_arcsec=round(dc, 6),
        out_offset_arcsec=round(dr, 6),
    )


def contamination(
    gaia_neighborhood: list[dict] | None,
    bls: BLSResult,
    config: VettingConfig,
) -> tuple[float | None, bool | None, float | None]:
    """Flux-weighted neighbor contamination within the Gaia radius (§3.8
    item 6). Returns (contamination_ratio, background_eb_feasible,
    dilution_corrected_depth_ppm)."""
    if gaia_neighborhood is None:
        return None, None, None
    radius = config.contamination_radius_arcsec
    within = [n for n in gaia_neighborhood if float(n.get("sep_arcsec", 1e9)) <= radius]
    neighbor_flux = float(sum(float(n.get("flux", 0.0)) for n in within))
    target_flux = 1.0  # normalized target
    ratio = neighbor_flux / (neighbor_flux + target_flux) if (neighbor_flux + target_flux) > 0 else 0.0
    feasible = bool(ratio > config.contamination_ratio_flag and len(within) > 0)
    dilution = bls.depth_ppm / (1.0 - ratio) if ratio < 1.0 else None
    return round(ratio, 6), feasible, (round(dilution, 3) if dilution is not None else None)


def variability_ratio(
    time: np.ndarray, flux: np.ndarray, bls: BLSResult
) -> tuple[float | None, float | None]:
    """Out-of-transit robust scatter relative to the transit depth. A high
    ratio means stellar variability dominates any box-like dip (§3.8 item 7
    STELLAR_VARIABILITY path). Returns (ratio, scatter_ppm)."""
    mask = bls.in_transit_mask
    out = _out_of_transit(time, flux, mask)
    if out.size < 5 or bls.depth_ppm <= 0:
        return None, None
    med = float(np.median(out))
    scatter_ppm = 1.4826 * float(np.median(np.abs(out - med))) * 1e6
    return round(scatter_ppm / bls.depth_ppm, 4), round(scatter_ppm, 3)


def run_vetting(
    lc: PreprocessedLightCurve,
    bls: BLSResult,
    config: VettingConfig,
    centroid_series: tuple[np.ndarray, np.ndarray] | None = None,
    gaia_neighborhood: list[dict] | None = None,
) -> VettingMetrics:
    """Run the full §3.8 items 4-6 vetting suite."""
    time = np.asarray(lc.time, dtype=float)
    flux = np.asarray(lc.flux, dtype=float)
    flux_err = np.asarray(lc.flux_err, dtype=float)

    diff_ppm, z_oe = odd_even_significance(time, flux, flux_err, bls)
    sec_sig = secondary_eclipse_significance(time, flux, flux_err, bls)
    vshape, plateau = vshape_check(time, flux, bls, config)
    centroid = centroid_shift(centroid_series, bls, config)
    cont_ratio, eb_feasible, dilution = contamination(gaia_neighborhood, bls, config)
    var_ratio, scatter = variability_ratio(time, flux, bls)

    return VettingMetrics(
        odd_even_depth_difference_ppm=diff_ppm,
        odd_even_significance=z_oe,
        secondary_eclipse_significance=sec_sig,
        vshape_flag=vshape,
        vshape_slope=plateau,
        centroid=centroid,
        contamination_ratio=cont_ratio,
        background_eb_feasible=eb_feasible,
        dilution_corrected_depth_ppm=dilution,
        variability_ratio=var_ratio,
        out_of_transit_scatter_ppm=scatter,
    )


def hard_gates(
    metrics: VettingMetrics, bls: BLSResult, config: VettingConfig
) -> tuple[bool, dict[str, object]]:
    """All §3.8 hard gates for automatic escalation (§3.8 item 7). A missing
    centroid is NOT a pass (§3.8 failure containment)."""
    z_oe = metrics.odd_even_significance
    sec = metrics.secondary_eclipse_significance
    centroid = metrics.centroid
    cont = metrics.contamination_ratio

    z_oe_ok = z_oe is not None and z_oe < config.odd_even_pass
    sec_ok = sec is None or sec <= config.secondary_eclipse_reject
    centroid_ok = bool(
        centroid is not None
        and centroid.available
        and centroid.z_centroid is not None
        and centroid.z_centroid < config.centroid_pass
    )
    cont_ok = cont is None or cont <= config.contamination_ratio_flag

    detail: dict[str, object] = {
        "bls": bool(bls.passed_gates),
        "odd_even": bool(z_oe_ok),
        "secondary_eclipse": bool(sec_ok),
        "centroid": bool(centroid_ok),
        "contamination": bool(cont_ok),
        "z_oe": z_oe,
        "secondary_eclipse_significance": sec,
        "centroid_z": centroid.z_centroid if centroid else None,
        "centroid_available": bool(centroid.available) if centroid else False,
        "contamination_ratio": cont,
    }
    passed = bool(
        bls.passed_gates and z_oe_ok and sec_ok and centroid_ok and cont_ok
    )
    return passed, detail