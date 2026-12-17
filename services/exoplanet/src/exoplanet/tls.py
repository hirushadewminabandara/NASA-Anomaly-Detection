"""Transit Least Squares corroboration (parent §3.8 item 3, scope D5).

TLS runs an independent transit search and corroborates the BLS detection:
corroboration requires the TLS period to match BLS (within tolerance) AND
``TLS SDE >= 7.1``. On disagreement the pipeline invokes harmonic (1:1, 1:2,
2:1) + model comparison rather than selecting the "more desirable" answer.

BOUNDARY (documented, scope D5/D11): the full ``transitleastsquares`` package
(Bayesian evidence, limb darkening, physical trapezoid likelihood) is NOT a
dependency. This scaffold implements a minimal TLS-compatible check: an
independent box-scan periodogram (coarser grid than BLS) whose SDE is gated,
plus a trapezoid shape-consistency fit at the best period and the harmonic /
model-comparison disagreement logic. The residual-after-masking path (§3.8:
"run on residuals after each accepted BLS signal is masked") is implemented
for secondary-signal noting.
"""

from __future__ import annotations

import numpy as np

from .bls import _period_grid, _scan_period, duration_grid, in_transit_mask
from .config import TLSConfig, BLSConfig
from .models import BLSResult, PreprocessedLightCurve, TLSResult


def _robust_sde(periodogram: np.ndarray) -> float:
    med = float(np.median(periodogram))
    mad = float(np.median(np.abs(periodogram - med)))
    robust_sigma = 1.4826 * mad if mad > 0 else (float(np.std(periodogram)) or 1.0)
    peak = float(np.max(periodogram)) if periodogram.size else 0.0
    return (peak - med) / robust_sigma if robust_sigma > 0 else 0.0


def _scan_lc(
    time: np.ndarray,
    flux: np.ndarray,
    err2: np.ndarray,
    periods: np.ndarray,
    durs: np.ndarray,
    offsets: np.ndarray,
    t_min: float,
) -> tuple[np.ndarray, dict]:
    periodogram = np.empty(periods.size, dtype=float)
    best = None
    for i, p in enumerate(periods):
        res = _scan_period(time, flux, err2, float(p), durs, offsets, t_min)
        periodogram[i] = res["power"] if np.isfinite(res["power"]) else 0.0
        if best is None or res["power"] > best["power"]:
            best = dict(res, period=float(p))
    return periodogram, (best or {"period": 0.0, "power": 0.0, "depth": 0.0,
                                  "depth_snr": 0.0, "duration": durs[0],
                                  "center_phase": 0.0, "n_in": 0})


def _trapezoid_consistency(
    time: np.ndarray, flux: np.ndarray, bls: BLSResult
) -> dict:
    """Fit a trapezoid (flat bottom + linear ingress/egress) at the BLS period
    and report the ingress fraction - the 'physical shape' TLS emphasises where
    BLS uses a pure box. Scaffold-level shape diagnostic."""
    mask = bls.in_transit_mask
    out = {
        "ingress_fraction": None,
        "trapezoid_depth_ppm": None,
        "box_depth_ppm": round(bls.depth_ppm, 3),
    }
    if mask is None or not np.any(mask):
        return out
    # local out-of-transit baseline
    baseline = float(np.median(flux[~mask])) if np.any(~mask) else 1.0
    in_flux = (baseline - flux[mask]) * 1e6  # positive depths, ppm
    if in_flux.size < 4:
        return out
    # order the in-transit points by phase distance from centre to expose the
    # ingress/egress ramps; ingress fraction ~ ramp width / total duration.
    order = np.argsort(np.abs(np.arange(in_flux.size) - in_flux.size / 2))
    sorted_depth = in_flux[order]
    half = max(sorted_depth.size // 2, 1)
    plateau = float(np.median(sorted_depth[: max(half // 2, 1)])) if sorted_depth.size else 0.0
    edge = float(np.mean(sorted_depth[-max(half // 4, 1):])) if sorted_depth.size else 0.0
    if plateau > 0:
        out["ingress_fraction"] = round(float(min(max(edge / plateau, 0.0), 1.0)), 4)
        out["trapezoid_depth_ppm"] = round(plateau, 3)
    return out


def harmonic_periods(period: float, harmonics: list[float]) -> list[float]:
    """1:1, 1:2, 2:1 candidate periods (harmonics as multipliers of P)."""
    return [period * h for h in harmonics]


def model_comparison(
    bls: BLSResult, tls_period: float | None, tls_sde: float | None, harmonics: list[float]
) -> dict:
    """Harmonic + model comparison on disagreement. NEVER selects the 'more
    desirable' answer - it records both hypotheses for review (§3.8 item 3)."""
    harmonics_tested: list[dict] = []
    for h in harmonics:
        candidate = (tls_period or 0.0) * h
        ratio = (candidate / bls.period_days) if bls.period_days else 0.0
        harmonics_tested.append(
            {
                "harmonic": h,
                "candidate_period_days": round(candidate, 6),
                "ratio_to_bls": round(ratio, 6),
                "matches_bls": bool(abs(ratio - 1.0) < 0.02),
            }
        )
    return {
        "bls_period_days": round(bls.period_days, 6),
        "tls_period_days": round(tls_period, 6) if tls_period else None,
        "bls_sde": round(bls.bls_sde, 3),
        "tls_sde": round(tls_sde, 3) if tls_sde is not None else None,
        "bls_depth_ppm": round(bls.depth_ppm, 3),
        "harmonics_tested": harmonics_tested,
        "selection_policy": "review_required_no_autoselect",
    }


def tls_search(
    lc: PreprocessedLightCurve,
    bls: BLSResult,
    config_tls: TLSConfig,
    config_bls: BLSConfig,
) -> TLSResult:
    """Independent TLS-compatible search + corroboration of ``bls``."""
    time = np.asarray(lc.time, dtype=float)
    flux = np.asarray(lc.flux, dtype=float)
    err2 = np.asarray(lc.flux_err, dtype=float) ** 2
    t_min = float(time[0])
    baseline = float(time[-1] - t_min)

    # Coarser grid than BLS (independent search, documented proxy).
    periods, _df = _period_grid(config_bls, baseline)
    if periods.size > 1:
        periods = periods[::2]
    durs = duration_grid(config_bls, lc.cadence_seconds)
    offsets = np.linspace(0.0, 1.0, max(int(config_bls.phase_offsets // 2), 8), endpoint=False)

    periodogram, best = _scan_lc(time, flux, err2, periods, durs, offsets, t_min)
    tls_sde = _robust_sde(periodogram)
    tls_period = float(best["period"]) if best else None

    # Corroboration: period match (within 1%) AND SDE >= 7.1.
    period_match = bool(
        tls_period is not None
        and bls.period_days > 0
        and abs(tls_period - bls.period_days) / bls.period_days <= 0.01
    )
    sde_ok = bool(tls_sde is not None and tls_sde >= config_tls.sde_min)
    corroborates = bool(period_match and sde_ok)

    harmonics_tested = harmonic_periods(tls_period or 0.0, config_tls.harmonics)
    comparison = model_comparison(bls, tls_period, tls_sde, config_tls.harmonics)
    comparison["trapezoid"] = _trapezoid_consistency(time, flux, bls)
    comparison["corroborates"] = corroborates

    # Residual-after-masking path (§3.8): note any secondary signal left after
    # the accepted BLS transit is masked (multi-planet awareness; not gated).
    residual_note = None
    if bls.in_transit_mask is not None and np.any(bls.in_transit_mask):
        resid_flux = flux.copy()
        m = bls.in_transit_mask
        baseline_level = float(np.median(flux[~m])) if np.any(~m) else 1.0
        resid_flux[m] = baseline_level
        _, resid_best = _scan_lc(time, resid_flux, err2, periods[::4], durs, offsets[::2], t_min)
        residual_note = {
            "secondary_period_days": round(float(resid_best.get("period", 0.0)), 6),
            "secondary_power": round(float(resid_best.get("power", 0.0)), 3),
            "note": "residual scan is informational; not a gated detection",
        }
    comparison["residual_after_masking"] = residual_note

    return TLSResult(
        tls_sde=float(tls_sde) if tls_sde is not None else None,
        period_days=tls_period,
        corroborates=corroborates,
        disagreement=not corroborates,
        harmonics_tested=harmonics_tested,
        model_comparison=comparison,
    )