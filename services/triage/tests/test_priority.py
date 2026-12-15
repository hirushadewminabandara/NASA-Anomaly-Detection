"""AC1 priority tests (task R3): formula, clipping, penalties, fixed order."""
from __future__ import annotations

from dataclasses import replace

import pytest

from conftest import NOW, load_candidate_fixture, load_crossmatch_fixture
from triage.models import PriorityInputs, ScoreBlock
from triage.priority import compute_priority
from triage.stale import evaluate_stale


def codes(b):
    """Penalty codes in the order they were applied."""
    return tuple(code for code, _ in b.penalties_applied)


def _breakdown(cand, xm, config):
    stale_eval = evaluate_stale(
        evidence_state=xm.evidence_state,
        evidence_retry_count=cand.evidence_retry_count,
        evidence_last_attempt_at=cand.evidence_last_attempt_at,
        now=NOW,
        caps=config.stale_caps,
    )
    return compute_priority(cand, xm, stale_eval=stale_eval, config=config)


def test_p0_formula_exact(config):
    """0.30*0.95 + 0.20*0.95 + 0.15*0.80 + 0.15*0.95 + 0.10*0.85 + 0.10*0.90."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    b = _breakdown(cand, xm, config)
    assert b.priority == pytest.approx(0.8975, abs=1e-9)
    assert b.penalties_applied == ()


def test_known_match_formula(config):
    cand = load_candidate_fixture("candidate_known_match")
    xm = load_crossmatch_fixture("candidate_known_match")
    b = _breakdown(cand, xm, config)
    assert b.priority == pytest.approx(0.571, abs=1e-9)
    assert b.penalties_applied == ()


def test_p3_formula(config):
    cand = load_candidate_fixture("candidate_p3_low_priority")
    xm = load_crossmatch_fixture("candidate_p3_low_priority")
    b = _breakdown(cand, xm, config)
    assert b.priority == pytest.approx(0.2425, abs=1e-9)


def test_low_real_probability_penalty(config):
    """P(real) < 0.95 subtracts the configured penalty (0.23 - 0.10 = 0.13)."""
    cand = load_candidate_fixture("candidate_artifact")
    xm = load_crossmatch_fixture("candidate_artifact")
    b = _breakdown(cand, xm, config)
    assert codes(b) == ("low_real_probability",)
    assert b.priority == pytest.approx(0.13, abs=1e-9)


def test_incomplete_coverage_penalty(config):
    """Coverage utility < 0.80 subtracts (0.44 - 0.10 = 0.34)."""
    cand = load_candidate_fixture("candidate_incomplete_evidence")
    xm = load_crossmatch_fixture("candidate_incomplete_evidence")
    b = _breakdown(cand, xm, config)
    assert codes(b) == ("incomplete_coverage",)
    assert b.priority == pytest.approx(0.34, abs=1e-9)


def test_all_penalties_clip_to_zero(config):
    """Stale fixture fires four penalties: 0.355 - 0.55 -> clipped to 0.0."""
    cand = load_candidate_fixture("candidate_stale_eligible")
    xm = load_crossmatch_fixture("candidate_stale_eligible")
    b = _breakdown(cand, xm, config)
    assert codes(b) == (
        "low_real_probability",
        "incomplete_coverage",
        "stale_evidence",
        "sso_screen_unavailable",
    )
    assert b.priority == pytest.approx(0.0)


def test_clip_at_one(config):
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(load_crossmatch_fixture("candidate_p0_anomaly"), coverage_utility=1.0)
    cand = replace(
        cand,
        scores=ScoreBlock(real_probability=1.0, anomaly_score=1.0),
        priority_inputs=PriorityInputs(
            class_utility=1.0, rarity=1.0, urgency=1.0,
            feasibility=1.0, evidence_quality=1.0,
        ),
    )
    b = _breakdown(cand, xm, config)
    assert b.priority == pytest.approx(1.0)
    assert b.penalties_applied == ()


def test_crowded_field_penalty(config):
    cand = replace(
        load_candidate_fixture("candidate_p0_anomaly"), crowded_field_ambiguity=True
    )
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    b = _breakdown(cand, xm, config)
    assert codes(b) == ("crowded_field",)
    assert b.priority == pytest.approx(0.8475, abs=1e-9)


def test_sso_screen_penalty(config):
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(
        load_crossmatch_fixture("candidate_p0_anomaly"),
        solar_system_screen="SCREENING_UNAVAILABLE",
    )
    b = _breakdown(cand, xm, config)
    assert codes(b) == ("sso_screen_unavailable",)
    assert b.priority == pytest.approx(0.7475, abs=1e-9)


def test_penalty_order_is_fixed(config):
    """All five penalties fire; the breakdown must list them in the fixed
    order documented in priority.py (low_real, coverage, stale, crowded, sso)."""
    cand = replace(
        load_candidate_fixture("candidate_stale_eligible"),
        crowded_field_ambiguity=True,
    )
    xm = load_crossmatch_fixture("candidate_stale_eligible")
    b = _breakdown(cand, xm, config)
    assert codes(b) == (
        "low_real_probability",
        "incomplete_coverage",
        "stale_evidence",
        "crowded_field",
        "sso_screen_unavailable",
    )
    assert b.priority == pytest.approx(0.0)  # 0.355 - 0.60 clipped