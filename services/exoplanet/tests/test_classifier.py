"""Classifier scaffold tests (parent §3.8 item 7, R5).

Fixture-backed deterministic scaffold - no ML training. These tests pin the
disposition logic, the precedence order (detection guard -> quality ->
centroid -> variability -> secondary/odd-even -> planet), the P >= 0.80
automatic-escalation threshold, and every abstain reason. The five §4.8 labels
plus INCOMPLETE_EVIDENCE/UNKNOWN containment are each exercised.
"""

from __future__ import annotations

import pytest

from exoplanet.classifier import classify
from exoplanet.models import (
    BLSResult,
    CentroidStats,
    DISPOSITION_BACKGROUND_EB,
    DISPOSITION_ECLIPSING_BINARY,
    DISPOSITION_INCOMPLETE_EVIDENCE,
    DISPOSITION_INSTRUMENTAL,
    DISPOSITION_PLANET_CANDIDATE,
    DISPOSITION_STELLAR_VARIABILITY,
    DISPOSITION_UNKNOWN,
    VettingMetrics,
)

ALL_GATES = ("sde", "depth_snr", "transits", "quality")


def _bls(gates=ALL_GATES):
    gd = {
        "sde": "sde" in gates,
        "depth_snr": "depth_snr" in gates,
        "transits": "transits" in gates,
        "quality": "quality" in gates,
        "sde_value": 10.0 if "sde" in gates else 3.0,
        "depth_snr_value": 15.0 if "depth_snr" in gates else 2.0,
        "transit_count": 5 if "transits" in gates else 1,
        "quality_concentration": 0.0 if "quality" in gates else 0.9,
    }
    return BLSResult(
        period_days=3.0, epoch_bjd_tdb=2459000.3, depth_ppm=1000.0,
        duration_hours=3.0, transit_count=gd["transit_count"],
        bls_depth_snr=gd["depth_snr_value"], bls_sde=gd["sde_value"],
        passed_gates=len(gates) == 4, gate_detail=gd,
    )


def _metrics(z_oe=1.0, sec=0.5, ratio=0.5, centroid_z=0.5,
             centroid_available=True, contam=None, vshape=False):
    centroid = (
        CentroidStats(z_centroid=centroid_z, available=True)
        if centroid_available
        else CentroidStats(available=False, reason="CENTROID_UNAVAILABLE")
    )
    return VettingMetrics(
        odd_even_depth_difference_ppm=100.0,
        odd_even_significance=z_oe,
        secondary_eclipse_significance=sec,
        vshape_flag=vshape,
        vshape_slope=1.0 if not vshape else 3.0,
        centroid=centroid,
        contamination_ratio=contam,
        background_eb_feasible=None,
        dilution_corrected_depth_ppm=None,
        variability_ratio=ratio,
        out_of_transit_scatter_ppm=500.0,
    )


def _run(config, metrics, bls, hard):
    return classify(metrics, bls, config.vetting, config.classifier, hard)


# ------------------------------------------------------------ planet path
def test_clean_candidate_escalates(config):
    res = _run(config, _metrics(), _bls(), hard=True)
    assert res.disposition == DISPOSITION_PLANET_CANDIDATE
    assert res.planet_candidate_probability >= config.classifier.p_planet_candidate_threshold
    assert res.hard_gates_passed is True
    assert res.abstain_reason is None
    assert res.model_version == config.classifier.model_version


def test_vshape_penalty_blocks_auto_escalation(config):
    """A V-shaped dip loses score; even with hard gates passed it must not
    auto-escalate at P < 0.80 (abstain for review instead)."""
    res = _run(config, _metrics(vshape=True), _bls(), hard=True)
    assert res.disposition != DISPOSITION_PLANET_CANDIDATE
    assert res.planet_candidate_probability < config.classifier.p_planet_candidate_threshold
    assert res.abstain_reason == "LOW_PROBABILITY"


# ---------------------------------------------------------- detection guard
def test_noise_fit_never_eb_classifies(config):
    """Regression (Tract 5): a spurious fit failing the transit-count gate
    must abstain, not EB-classify on a meaningless odd/even statistic."""
    bls = _bls(gates=("sde", "depth_snr"))  # transits + quality gates failed
    res = _run(config, _metrics(z_oe=9.5, sec=8.0), bls, hard=False)
    assert res.disposition == DISPOSITION_UNKNOWN
    assert res.abstain_reason == "BLS_GATES_FAILED"


def test_quality_concentration_is_instrumental(config):
    bls = _bls(gates=("sde", "depth_snr", "transits"))  # quality gate failed
    res = _run(config, _metrics(), bls, hard=False)
    assert res.disposition == DISPOSITION_INSTRUMENTAL
    assert res.abstain_reason is None


# ------------------------------------------------------ rejection dispositions
def test_secondary_eclipse_rejects_as_eb(config):
    res = _run(config, _metrics(sec=8.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_ECLIPSING_BINARY


def test_odd_even_rejects_as_eb(config):
    res = _run(config, _metrics(z_oe=6.0, sec=0.5), _bls(), hard=False)
    assert res.disposition == DISPOSITION_ECLIPSING_BINARY


def test_centroid_offset_rejects_as_background_eb(config):
    res = _run(config, _metrics(centroid_z=6.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_BACKGROUND_EB


def test_variability_dominates(config):
    res = _run(config, _metrics(ratio=3.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_STELLAR_VARIABILITY
    assert res.planet_candidate_probability < config.classifier.p_planet_candidate_threshold


# --------------------------------------------------------------- precedence
def test_centroid_beats_variability(config):
    """An off-target photocenter is decisive regardless of variability."""
    res = _run(config, _metrics(centroid_z=6.0, ratio=3.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_BACKGROUND_EB


def test_variability_beats_eb_shapes(config):
    """On a variability-dominated curve the odd/even and secondary statistics
    are unreliable, so variability takes precedence (provisional ordering)."""
    res = _run(config, _metrics(ratio=3.0, sec=8.0, z_oe=6.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_STELLAR_VARIABILITY


# ------------------------------------------------------------------ abstains
def test_hard_gate_failure_abstains_low_probability(config):
    res = _run(config, _metrics(), _bls(), hard=False)
    assert res.disposition == DISPOSITION_UNKNOWN
    assert res.abstain_reason == "LOW_PROBABILITY"


def test_missing_centroid_is_incomplete_evidence(config):
    res = _run(config, _metrics(centroid_available=False), _bls(), hard=False)
    assert res.disposition == DISPOSITION_INCOMPLETE_EVIDENCE
    assert res.abstain_reason == "CENTROID_UNAVAILABLE"


def test_odd_even_review_band_abstains(config):
    res = _run(config, _metrics(z_oe=4.0), _bls(), hard=False)
    assert res.disposition == DISPOSITION_UNKNOWN
    assert res.abstain_reason == "ODD_EVEN_REVIEW"


def test_all_dispositions_are_valid(config):
    from exoplanet.models import VALID_DISPOSITIONS

    cases = [
        (_metrics(), _bls(), True),
        (_metrics(sec=8.0), _bls(), False),
        (_metrics(z_oe=6.0), _bls(), False),
        (_metrics(centroid_z=6.0), _bls(), False),
        (_metrics(ratio=3.0), _bls(), False),
        (_metrics(), _bls(("sde", "depth_snr")), False),
        (_metrics(), _bls(("sde", "depth_snr", "transits")), False),
        (_metrics(centroid_available=False), _bls(), False),
        (_metrics(z_oe=4.0), _bls(), False),
    ]
    for metrics, bls, hard in cases:
        res = _run(config, metrics, bls, hard)
        assert res.disposition in VALID_DISPOSITIONS
        assert res.planet_candidate_probability is not None
        assert 0.0 <= res.planet_candidate_probability <= 1.0