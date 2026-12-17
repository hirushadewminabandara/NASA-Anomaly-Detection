"""Box Least Squares transit search (parent §3.8 item 2, scope D4).

Unbinned box-model fit: for each trial period the series is phase-folded and
sorted, then every (phase-offset x trial-duration) box is evaluated in O(1)
via cumulative sums (circular windows handled explicitly). The signal residue
``depth^2 * n_in * n_out / N`` ranks boxes; the periodogram is the per-period
maximum. SDE is the robust (median/MAD) prominence of the peak, per §3.8.

Initial gates (§3.8 item 2): SDE >= 7.0, depth_snr >= 8, >= 3 transits, and
no quality-flag concentration. Two-transit long-period candidates may enter
review but cannot be auto-confirmed (min_transits_review).
"""

from __future__ import annotations

import numpy as np

from .config import BLSConfig
from .models import BLSResult, LightCurve, PreprocessedLightCurve

_CADENCE_DAYS = 86400.0


def duration_grid(config: BLSConfig, cadence_seconds: float) -> np.ndarray:
    """Duration grid 0.04-0.30 d (config), adapted to cadence: drop durations
    shorter than ~3 cadences (unresolvable)."""
    lo = float(config.duration_min_days)
    hi = float(config.duration_max_days)
    n = max(int(config.duration_grid_size), 3)
    grid = np.linspace(lo, hi, n)
    cadence_days = cadence_seconds / _CADENCE_DAYS
    grid = grid[grid >= max(3.0 * cadence_days, lo * 0.999)]
    return grid if grid.size else np.array([lo])


def _period_grid(config: BLSConfig, baseline_days: float) -> tuple[np.ndarray, float]:
    """Coarse frequency grid -> periods. Returns (periods, freq_step)."""
    p_min = float(config.period_min_days)
    p_max = min(float(config.period_max_cap_days), baseline_days / 2.0)
    if p_max <= p_min:
        p_max = p_min * 1.0001
    f_min, f_max = 1.0 / p_max, 1.0 / p_min
    df = 1.0 / (float(config.frequency_oversample) * max(baseline_days, 1e-9))
    freqs = np.arange(f_min, f_max + df / 2.0, df)
    if freqs.size == 0:
        freqs = np.array([(f_min + f_max) / 2.0])
    return 1.0 / freqs, df


def _scan_period(
    time: np.ndarray,
    flux: np.ndarray,
    err2: np.ndarray,
    period: float,
    durations: np.ndarray,
    offsets: np.ndarray,
    t_min: float,
) -> dict:
    """Best box for one trial period. Vectorised over phase offsets."""
    n = time.size
    phase = (time - t_min) / period
    phase = phase - np.floor(phase)  # [0, 1)
    order = np.argsort(phase, kind="stable")
    sp = phase[order]
    sf = flux[order]
    se2 = err2[order]

    cs_f = np.concatenate([[0.0], np.cumsum(sf)])
    cs_e = np.concatenate([[0.0], np.cumsum(se2)])
    total_f = cs_f[n]
    total_e = cs_e[n]

    best = {
        "power": -np.inf,
        "depth": 0.0,
        "depth_snr": 0.0,
        "duration": float(durations[0]),
        "center_phase": 0.0,
        "n_in": 0,
    }
    for dur in durations:
        frac = dur / period
        x = offsets + frac
        wrap = x > 1.0
        a = np.searchsorted(sp, offsets, side="left")
        b = np.searchsorted(sp, np.minimum(x, 1.0), side="left")
        c = np.searchsorted(sp, x - 1.0, side="left")
        n_in = np.where(wrap, (n - a) + c, b - a)
        in_f = np.where(wrap, (total_f - cs_f[a]) + cs_f[c], cs_f[b] - cs_f[a])
        in_e = np.where(wrap, (total_e - cs_e[a]) + cs_e[c], cs_e[b] - cs_e[a])
        n_out = n - n_in
        out_f = total_f - in_f
        out_e = total_e - in_e

        base_valid = (n_in >= 3) & (n_out >= 3)
        if not np.any(base_valid):
            continue
        with np.errstate(divide="ignore", invalid="ignore"):
            depth = np.where(
                base_valid, out_f / np.maximum(n_out, 1) - in_f / np.maximum(n_in, 1), -np.inf
            )
            # Transit search fits DIPS only (depth = out_mean - in_mean > 0):
            # a box on a brightening is not a transit candidate, and depth^2
            # would otherwise rank noise bumps equally to dips.
            valid = base_valid & (depth > 0.0)
            depth_err = np.sqrt(
                np.where(valid, in_e / np.maximum(n_in, 1) ** 2 + out_e / np.maximum(n_out, 1) ** 2, np.inf)
            )
            snr = np.where(valid & (depth_err > 0), depth / np.maximum(depth_err, 1e-30), -np.inf)
            power = np.where(valid, depth**2 * n_in * n_out / n, -np.inf)
        j = int(np.argmax(power))
        if power[j] > best["power"] and np.isfinite(power[j]):
            center = (offsets[j] + frac / 2.0) % 1.0
            best = {
                "power": float(power[j]),
                "depth": float(depth[j]),
                "depth_snr": float(snr[j]),
                "duration": float(dur),
                "center_phase": float(center),
                "n_in": int(n_in[j]),
            }
    return best


def in_transit_mask(
    time: np.ndarray, epoch: float, period: float, duration_days: float
) -> np.ndarray:
    """Boolean mask of points within +/- duration/2 of any transit centre."""
    if period <= 0:
        return np.zeros(time.size, dtype=bool)
    ph = (time - epoch) / period
    ph = ph - np.floor(ph + 0.5)  # map to [-0.5, 0.5) in cycles
    half_width_cycles = (duration_days / 2.0) / period
    return np.abs(ph) <= half_width_cycles


def _quality_concentration(quality: np.ndarray | None, mask: np.ndarray, max_frac: float) -> tuple[float, bool]:
    """Fraction of in-transit points carrying a non-zero quality flag."""
    if quality is None or not np.any(mask):
        return 0.0, True
    q_in = quality[mask]
    frac = float(np.count_nonzero(q_in != 0)) / float(q_in.size)
    return frac, frac <= max_frac


def bls_search(
    lc: PreprocessedLightCurve | LightCurve, config: BLSConfig
) -> BLSResult:
    """Run the BLS search; returns the best-fit + periodogram + gate detail."""
    time = np.asarray(lc.time, dtype=float)
    flux = np.asarray(lc.flux, dtype=float)
    flux_err = np.asarray(lc.flux_err, dtype=float)
    quality = getattr(lc, "quality", None)
    n = time.size
    if n < 10:
        return BLSResult(
            period_days=0.0, epoch_bjd_tdb=0.0, depth_ppm=0.0, duration_hours=0.0,
            transit_count=0, bls_depth_snr=0.0, bls_sde=0.0, passed_gates=False,
            gate_detail={"reason": "too_few_points"},
        )

    t_min = float(time[0])
    baseline = float(time[-1] - t_min)
    periods, df = _period_grid(config, baseline)
    durs = duration_grid(config, lc.cadence_seconds)
    offsets = np.linspace(0.0, 1.0, max(int(config.phase_offsets), 8), endpoint=False)
    err2 = flux_err.astype(float) ** 2

    # Coarse scan.
    periodogram = np.empty(periods.size, dtype=float)
    coarse_best = None
    for i, p in enumerate(periods):
        res = _scan_period(time, flux, err2, float(p), durs, offsets, t_min)
        periodogram[i] = res["power"] if np.isfinite(res["power"]) else 0.0
        if coarse_best is None or res["power"] > coarse_best["power"]:
            coarse_best = dict(res, period=float(p))

    # SDE: robust (median/MAD) prominence of the periodogram peak (§3.8).
    med = float(np.median(periodogram))
    mad = float(np.median(np.abs(periodogram - med)))
    robust_sigma = 1.4826 * mad if mad > 0 else (float(np.std(periodogram)) or 1.0)
    peak = float(np.max(periodogram))
    sde = (peak - med) / robust_sigma if robust_sigma > 0 else 0.0

    # Local refinement around the coarse best (finer frequency step).
    p_best = coarse_best["period"]
    refine_n = max(int(config.refine_factor), 2)
    half_span = p_best * p_best * df  # one coarse frequency step in period space
    refined = np.linspace(p_best - half_span, p_best + half_span, refine_n)
    refined = refined[refined > 0]
    best = dict(coarse_best)
    for p in refined:
        res = _scan_period(time, flux, err2, float(p), durs, offsets, t_min)
        if res["power"] > best["power"]:
            best = dict(res, period=float(p))

    # Second-stage period refinement: denser frequency sampling around the
    # stage-1 best. Over a long baseline a residual period error drifts the
    # late transits out of the box and biases the fitted depth, so tighten
    # the ephemeris before the phase/duration refinement below.
    p1 = float(best["period"])
    step1 = (2.0 * half_span) / max(refine_n - 1, 1)
    stage2 = np.linspace(p1 - step1, p1 + step1, 2 * refine_n)
    stage2 = stage2[stage2 > 0]
    for p in stage2:
        res = _scan_period(time, flux, err2, float(p), durs, offsets, t_min)
        if res["power"] > best["power"]:
            best = dict(res, period=float(p))

    # Fine phase + duration refinement around the best box (§3.8 item 2):
    # the coarse offset grid quantizes the epoch to ~P / phase_offsets, which
    # biases the box depth when its edges straddle the transit, so rescan
    # locally at refine_factor x density in phase and in duration.
    period = float(best["period"])
    coarse_step = 1.0 / max(int(config.phase_offsets), 8)
    frac0 = float(best["duration"]) / period
    start0 = (float(best["center_phase"]) - frac0 / 2.0) % 1.0
    span = 1.5 * coarse_step
    fine_offsets = (start0 - span + np.linspace(0.0, 2.0 * span, 4 * refine_n)) % 1.0
    d0 = float(best["duration"])
    d_step = (float(durs[-1]) - float(durs[0])) / (len(durs) - 1) if len(durs) > 1 else d0 * 0.1
    fine_durs = np.linspace(max(d0 - 0.5 * d_step, 1e-3), d0 + 0.5 * d_step, refine_n)
    res_fine = _scan_period(time, flux, err2, period, fine_durs, fine_offsets, t_min)
    if np.isfinite(res_fine["power"]) and res_fine["power"] > best["power"]:
        best = dict(res_fine, period=period)

    period = float(best["period"])
    duration_days = float(best["duration"])
    depth = float(best["depth"])
    depth_ppm = depth * 1e6
    depth_snr = float(best["depth_snr"])
    center_phase = float(best["center_phase"])
    epoch = t_min + center_phase * period

    # Transit count + in-transit mask.
    mask = in_transit_mask(time, epoch, period, duration_days)
    transit_count = int(np.count_nonzero(mask) // max(1, round(duration_days / (lc.cadence_seconds / _CADENCE_DAYS))))
    # More robust: count transit events by phase wrapping.
    t_max = float(time[-1])
    if epoch <= t_max and period > 0:
        transit_count = int(np.floor((t_max - epoch) / period)) + 1
    else:
        transit_count = 0

    conc_frac, quality_ok = _quality_concentration(
        np.asarray(quality) if quality is not None else None, mask, config.quality_concentration_max
    )

    gate_detail = {
        "sde": bool(sde >= config.sde_min),
        "depth_snr": bool(depth_snr >= config.depth_snr_min),
        "transits": bool(transit_count >= config.min_transits),
        "quality": bool(quality_ok),
        "sde_value": round(float(sde), 3),
        "depth_snr_value": round(float(depth_snr), 3),
        "transit_count": transit_count,
        "quality_concentration": round(conc_frac, 4),
    }
    passed = all(
        [gate_detail["sde"], gate_detail["depth_snr"], gate_detail["transits"], gate_detail["quality"]]
    )

    # Depth/duration errors (propagated) for the schema.
    n_in = max(int(best["n_in"]), 1)
    n_out = max(n - n_in, 1)
    mean_err2 = float(np.mean(err2)) if err2.size else 0.0
    depth_err = float(np.sqrt(mean_err2 * (1.0 / n_in + 1.0 / n_out))) if mean_err2 > 0 else None
    dur_err_hours = (duration_days * 24.0) / max(len(durs), 1) / 2.0  # half a grid step
    per_err_days = period * period * df / (max(len(refined), 1) * max(2 * refine_n - 1, 1))

    return BLSResult(
        period_days=period,
        epoch_bjd_tdb=epoch,
        depth_ppm=depth_ppm,
        duration_hours=duration_days * 24.0,
        transit_count=transit_count,
        bls_depth_snr=depth_snr,
        bls_sde=float(sde),
        depth_error_ppm=(depth_err * 1e6) if depth_err is not None else None,
        period_error_days=float(per_err_days),
        duration_error_hours=float(dur_err_hours),
        epoch_error_days=float(per_err_days),  # epoch error ~ period-grid error (documented scaffold approx)
        in_transit_mask=mask,
        periodogram=periodogram,
        period_grid=periods,
        passed_gates=bool(passed),
        gate_detail=gate_detail,
        periodogram_uri="",
    )