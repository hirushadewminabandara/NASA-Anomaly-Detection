"""Registry crossmatch tests (parent §3.8 registry likelihood + item 8, R6).

Covers: the §3.8 period tolerance max(5 sigma_P, 1e-4 P_registry), the
parent-fixed tier boundaries mirrored from crossmatch (Confirmed 0.995 /
Probable 0.90 / Ambiguous 0.10, >= semantics), joint period/epoch/harmonic
likelihood (1:1, 1:2, 2:1), epoch phase-residual wrapping, and REDISCOVERY
for TOI/KOI matches (never a new discovery). Fixture-backed; no network.
"""

from __future__ import annotations

import pytest

from exoplanet.models import (
    BLSResult,
    TIER_AMBIGUOUS,
    TIER_CONFIRMED,
    TIER_NO_MATCH,
    TIER_PROBABLE,
    TIER_REDISCOVERY,
)
from exoplanet.registry import (
    crossmatch_registry,
    epoch_phase_residual,
    match_posterior,
    period_tolerance,
    tier_for,
)


def _bls_solution(period, epoch, sigma_p=0.001):
    return BLSResult(
        period_days=period, epoch_bjd_tdb=epoch, depth_ppm=1000.0,
        duration_hours=3.0, transit_count=5, bls_depth_snr=15.0, bls_sde=10.0,
        period_error_days=sigma_p, passed_gates=True,
    )


# ------------------------------------------------------ tolerance + tiers (fixed)
def test_period_tolerance_formula(config):
    r = config.registry
    # 5 sigma dominates when sigma_P is meaningful
    assert period_tolerance(0.001, 5.0, r) == pytest.approx(max(5 * 0.001, 1e-4 * 5.0))
    # fractional floor dominates for very precise periods
    assert period_tolerance(1e-9, 5.0, r) == pytest.approx(1e-4 * 5.0)


def test_tier_boundaries_mirror_crossmatch(config):
    r = config.registry
    assert tier_for(1.0, r) == TIER_CONFIRMED
    assert tier_for(0.995, r) == TIER_CONFIRMED      # >= boundary
    assert tier_for(0.9949, r) == TIER_PROBABLE
    assert tier_for(0.90, r) == TIER_PROBABLE        # >= boundary
    assert tier_for(0.8999, r) == TIER_AMBIGUOUS
    assert tier_for(0.10, r) == TIER_AMBIGUOUS       # >= boundary
    assert tier_for(0.0999, r) == TIER_NO_MATCH


# ------------------------------------------------------- joint likelihood (§3.8)
def test_exact_match_is_confirmed(config):
    post, h = match_posterior(5.0, 0.001, 2459000.5, 5.0, 2459000.5, config.registry)
    assert post == pytest.approx(0.999)
    assert h == pytest.approx(1.0)
    assert tier_for(post, config.registry) == TIER_CONFIRMED


def test_period_only_match_is_probable(config):
    # epoch off by 0.3 cycles (> 0.1 tolerance) -> Probable band, blocks new
    e_obs = 2459000.5 + 0.3 * 5.0
    post, h = match_posterior(5.0, 0.001, e_obs, 5.0, 2459000.5, config.registry)
    assert 0.90 <= post < 0.995
    assert tier_for(post, config.registry) == TIER_PROBABLE


def test_harmonic_2to1_is_ambiguous(config):
    post, h = match_posterior(10.0, 0.001, 2459001.0, 5.0, 2459000.5, config.registry)
    assert h == pytest.approx(2.0)
    assert 0.10 <= post <= 0.50
    assert tier_for(post, config.registry) == TIER_AMBIGUOUS


def test_harmonic_1to2_is_ambiguous(config):
    post, h = match_posterior(2.5, 0.001, 2459001.0, 5.0, 2459000.5, config.registry)
    assert h == pytest.approx(0.5)
    assert 0.10 <= post <= 0.50


def test_no_period_agreement_is_zero(config):
    post, h = match_posterior(6.66, 0.001, 2459001.7, 5.0, 2459000.5, config.registry)
    assert post == 0.0
    assert h is None


def test_epoch_residual_wraps_integer_cycles(config):
    # whole cycles away == perfect phase agreement
    assert epoch_phase_residual(2459000.5 + 3 * 5.0, 2459000.5, 5.0) == pytest.approx(0.0)
    # 0.5 d offset at P=5 -> 0.1 cycles == exactly at the tolerance boundary
    assert epoch_phase_residual(2459000.5 + 0.5, 2459000.5, 5.0) == pytest.approx(0.1)
    post, _ = match_posterior(5.0, 0.001, 2459001.0, 5.0, 2459000.5, config.registry)
    assert post == pytest.approx(0.999)  # boundary still Confirmed (<=)


# ------------------------------------------------------------ fixture crossmatch
def test_crossmatch_tess_eb_confirmed_blocks_new_discovery(config, registry_fixtures):
    bls = _bls_solution(4.0, 2459000.2)  # exact "EB Test 1" entry
    res = crossmatch_registry(bls, registry_fixtures, config.registry)
    assert res.tess_eb_match_posterior == pytest.approx(0.999)
    assert res.tier == TIER_CONFIRMED
    assert res.blocks_new_discovery is True
    assert res.rediscovery is False


def test_crossmatch_nexsci_confirmed(config, registry_fixtures):
    bls = _bls_solution(12.3, 2459001.2)  # exact "TestPlanet c" entry
    res = crossmatch_registry(bls, registry_fixtures, config.registry)
    assert res.confirmed_planet_match_posterior == pytest.approx(0.999)
    assert res.tier == TIER_CONFIRMED
    assert res.blocks_new_discovery is True


def test_crossmatch_toi_koi_is_rediscovery(config, registry_fixtures):
    bls = _bls_solution(3.0, 2459000.3)  # exact "TOI 1234.01" entry
    res = crossmatch_registry(bls, registry_fixtures, config.registry)
    assert res.toi_koi_match == "TOI 1234.01"
    assert res.rediscovery is True
    assert res.tier == TIER_REDISCOVERY
    assert res.blocks_new_discovery is True  # never a new discovery


def test_crossmatch_no_match(config, registry_fixtures):
    bls = _bls_solution(6.66, 2459001.7)
    res = crossmatch_registry(bls, registry_fixtures, config.registry)
    assert res.confirmed_planet_match_posterior == 0.0
    assert res.tess_eb_match_posterior == 0.0
    assert res.toi_koi_match is None
    assert res.tier == TIER_NO_MATCH
    assert res.rediscovery is False
    assert res.blocks_new_discovery is False


def test_crossmatch_empty_fixtures_is_no_match(config):
    bls = _bls_solution(3.14, 2459000.15)
    res = crossmatch_registry(bls, {}, config.registry)
    assert res.tier == TIER_NO_MATCH
    assert res.matches == []
    assert res.best_match is None


def test_manifest_uris_passthrough(config, registry_fixtures):
    bls = _bls_solution(6.66, 2459001.7)
    uris = {"nasa_exoplanet_archive": "s3://astra-evidence/nexsci.json",
            "tess_eb": "s3://astra-evidence/tess-eb.json"}
    res = crossmatch_registry(bls, registry_fixtures, config.registry, manifest_uris=uris)
    assert res.exoplanet_archive_query_manifest == uris["nasa_exoplanet_archive"]
    assert res.tess_eb_query_manifest == uris["tess_eb"]