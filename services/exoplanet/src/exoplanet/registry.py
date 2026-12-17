"""Registry crossmatch (parent §3.8 registry likelihood + item 8, scope D8).

Fixture-backed joint period/epoch/alias likelihood over the NASA Exoplanet
Archive, TESS EB catalog, and TOI/KOI alias sources. Period agreement uses the
§3.8 tolerance ``|P - P_registry| <= max(5 sigma_P, 1e-4 P_registry)`` across
the 1:1, 1:2, 2:1 harmonics. Tier boundaries MIRROR crossmatch (parent-fixed,
PHASE1_EXIT_REVIEW B.5): Confirmed >= 0.995 (auto-close), Probable
0.90-0.995 (blocks new-discovery status), Ambiguous 0.10-0.90, No-match <
0.10. A TOI/KOI match marks REDISCOVERY, never a new discovery.

The agreement->posterior mapping is PROVISIONAL scaffold logic (TODO.md
pending calibration); the tolerance formula and tier boundaries are §3.8 /
parent-fixed and come from config.
"""

from __future__ import annotations

from .config import RegistryConfig
from .models import (
    BLSResult,
    RegistryMatch,
    RegistryResult,
    TIER_AMBIGUOUS,
    TIER_CONFIRMED,
    TIER_NO_MATCH,
    TIER_PROBABLE,
    TIER_REDISCOVERY,
)

# [PROVISIONAL] epoch phase-agreement tolerance in cycles (TODO.md).
_EPOCH_TOL_CYCLES = 0.1
# Provisional agreement->posterior anchors (TODO.md pending calibration).
_CONFIRMED_POSTERIOR = 0.999
_PROBABLE_BASE = 0.90
_PROBABLE_SPAN = 0.09
_HARMONIC_BASE = 0.10
_HARMONIC_SPAN = 0.40

_TIER_RANK = {
    TIER_NO_MATCH: 0,
    TIER_AMBIGUOUS: 1,
    TIER_REDISCOVERY: 2,
    TIER_PROBABLE: 2,
    TIER_CONFIRMED: 3,
}


def period_tolerance(sigma_p: float, p_reg: float, config: RegistryConfig) -> float:
    """§3.8 retrieval tolerance: max(5 sigma_P, 1e-4 P_registry)."""
    return max(config.period_tolerance_sigma * sigma_p, config.period_tolerance_frac * p_reg)


def epoch_phase_residual(e_obs: float, reg_epoch: float, p_h: float) -> float:
    """Phase residual (in cycles of the harmonic period) between the observed
    epoch and the nearest registry-ephemeris transit."""
    if p_h <= 0:
        return 1.0
    n = round((e_obs - reg_epoch) / p_h)
    predicted = reg_epoch + n * p_h
    return abs(e_obs - predicted) / p_h


def match_posterior(
    p_obs: float,
    sigma_p: float,
    e_obs: float,
    reg_period: float | None,
    reg_epoch: float | None,
    config: RegistryConfig,
) -> tuple[float, float | None]:
    """Joint period/epoch/harmonic likelihood -> posterior in [0, 1].

    Returns (posterior, harmonic). 1:1 + epoch agreement -> Confirmed anchor;
    1:1 period-only -> Probable band; harmonic (1:2 / 2:1) -> Ambiguous band;
    no period agreement -> 0.0."""
    if reg_period is None or reg_period <= 0 or p_obs <= 0 or reg_epoch is None:
        return 0.0, None
    tol = period_tolerance(sigma_p, reg_period, config)
    best: tuple[bool, float, float] | None = None  # (is_1to1, quality, harmonic)
    for h in config.harmonics:
        p_h = reg_period * h
        dp = abs(p_obs - p_h)
        if dp <= tol:
            quality = (1.0 - dp / tol) if tol > 0 else 1.0
            is_1to1 = abs(h - 1.0) < 1e-9
            if best is None or (is_1to1, quality) > (best[0], best[1]):
                best = (is_1to1, quality, h)
    if best is None:
        return 0.0, None
    is_1to1, quality, h = best
    if is_1to1:
        resid = epoch_phase_residual(e_obs, reg_epoch, reg_period * h)
        if resid <= _EPOCH_TOL_CYCLES:
            return _CONFIRMED_POSTERIOR, h
        return round(_PROBABLE_BASE + _PROBABLE_SPAN * quality, 4), h
    return round(_HARMONIC_BASE + _HARMONIC_SPAN * quality, 4), h


def tier_for(posterior: float, config: RegistryConfig) -> str:
    """Parent-fixed tier boundaries (mirror crossmatch tiers.py)."""
    if posterior >= config.tier_confirmed:
        return TIER_CONFIRMED
    if posterior >= config.tier_probable:
        return TIER_PROBABLE
    if posterior >= config.tier_ambiguous:
        return TIER_AMBIGUOUS
    return TIER_NO_MATCH


def _entry_id(entry: dict, *keys: str) -> str:
    for k in keys:
        if entry.get(k):
            return str(entry[k])
    return ""


def crossmatch_registry(
    bls: BLSResult,
    fixtures: dict[str, list[dict]],
    config: RegistryConfig,
    manifest_uris: dict[str, str] | None = None,
) -> RegistryResult:
    """Crossmatch the BLS solution against the (fixture-backed) registries."""
    sigma_p = bls.period_error_days if bls.period_error_days is not None else 0.0
    p_obs = bls.period_days
    e_obs = bls.epoch_bjd_tdb

    matches: list[RegistryMatch] = []
    best_planet_post = 0.0
    best_eb_post = 0.0
    toi_koi_match: str | None = None
    best_tier = TIER_NO_MATCH
    best_rank = 0

    def _scan(source: str, entries: list[dict], id_keys: tuple[str, ...], is_toi: bool) -> None:
        nonlocal best_planet_post, best_eb_post, toi_koi_match, best_tier, best_rank
        for reg in entries:
            post, h = match_posterior(
                p_obs, sigma_p, e_obs, reg.get("period_days"), reg.get("epoch_bjd_tdb"), config
            )
            mid = _entry_id(reg, *id_keys)
            if is_toi:
                if post > 0:
                    matches.append(
                        RegistryMatch(
                            source=source, match_id=mid, period_days=reg.get("period_days"),
                            epoch_bjd_tdb=reg.get("epoch_bjd_tdb"), posterior=post,
                            tier=TIER_REDISCOVERY, is_toi_koi=True, harmonic=h or 1.0,
                            period_agreement=True,
                        )
                    )
                    if toi_koi_match is None:
                        toi_koi_match = mid
                    if _TIER_RANK[TIER_REDISCOVERY] > best_rank:
                        best_tier, best_rank = TIER_REDISCOVERY, _TIER_RANK[TIER_REDISCOVERY]
                continue
            tier = tier_for(post, config)
            matches.append(
                RegistryMatch(
                    source=source, match_id=mid, period_days=reg.get("period_days"),
                    epoch_bjd_tdb=reg.get("epoch_bjd_tdb"), posterior=post, tier=tier,
                    harmonic=h or 1.0, period_agreement=post > 0,
                )
            )
            if source == "nasa_exoplanet_archive":
                best_planet_post = max(best_planet_post, post)
            else:
                best_eb_post = max(best_eb_post, post)
            if _TIER_RANK[tier] > best_rank:
                best_tier, best_rank = tier, _TIER_RANK[tier]

    _scan("nasa_exoplanet_archive", fixtures.get("nasa_exoplanet_archive", []), ("name", "id", "planet"), False)
    _scan("tess_eb", fixtures.get("tess_eb", []), ("name", "id", "tic"), False)
    _scan("toi_koi", fixtures.get("toi_koi", []), ("toi", "koi", "name"), True)

    best_match = max(matches, key=lambda m: m.posterior) if matches else None
    rediscovery = toi_koi_match is not None
    blocks_new_discovery = bool(
        best_planet_post >= config.tier_probable
        or best_eb_post >= config.tier_probable
        or rediscovery
    )
    manifests = manifest_uris or {}

    return RegistryResult(
        confirmed_planet_match_posterior=round(best_planet_post, 4),
        tess_eb_match_posterior=round(best_eb_post, 4),
        toi_koi_match=toi_koi_match,
        best_match=best_match,
        tier=best_tier,
        rediscovery=rediscovery,
        blocks_new_discovery=blocks_new_discovery,
        matches=matches,
        exoplanet_archive_query_manifest=manifests.get("nasa_exoplanet_archive"),
        tess_eb_query_manifest=manifests.get("tess_eb"),
    )