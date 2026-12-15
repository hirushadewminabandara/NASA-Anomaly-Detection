"""AC1 policy matrix: every routing case in the Phase 2 acceptance criteria.

Covers: known auto-close (0.998 + the 0.995 boundary), known_but_anomalous
route, Probable-tier non-close, artifact closure, EVIDENCE_STALE
non-escalation under both gate states, stale-caps route, incomplete
evidence within caps, gate ON/OFF eligible and ineligible routing,
SSO-screen-unavailable, non-terminal queries, coverage floor.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from conftest import NOW, load_candidate_fixture, load_crossmatch_fixture
from triage.gate import build_gate_context
from triage.models import ScoreBlock
from triage.policy import decide_policy
from triage.state_machine import CandidateState
from triage.stale import evaluate_stale


def _decide(candidate, crossmatch, config, gate):
    stale_eval = evaluate_stale(
        evidence_state=crossmatch.evidence_state,
        evidence_retry_count=candidate.evidence_retry_count,
        evidence_last_attempt_at=candidate.evidence_last_attempt_at,
        now=NOW,
        caps=config.stale_caps,
    )
    return decide_policy(
        candidate, crossmatch, config, gate=gate, stale_eval=stale_eval
    )


@pytest.fixture()
def gate_on(config):
    return build_gate_context(config)


@pytest.fixture()
def gate_off(gate_off_config):
    return build_gate_context(gate_off_config)


def test_known_auto_close(config, gate_on):
    """AC1: known_object_probability=0.998 -> AUTO_CLOSED_KNOWN."""
    cand = load_candidate_fixture("candidate_known_match")
    xm = load_crossmatch_fixture("candidate_known_match")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.AUTO_CLOSED_KNOWN
    assert d.reason == "KNOWN_AUTO_CLOSED"
    assert d.eligible is False


def test_known_auto_close_boundary(config, gate_on):
    """P_known == 0.995 exactly auto-closes (>= semantics, R2; App. B.5)."""
    cand = load_candidate_fixture("candidate_known_match")
    xm = replace(
        load_crossmatch_fixture("candidate_known_match"),
        known_object_probability=0.995,
        maximum_identity_tier="PROBABLE",
    )
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.AUTO_CLOSED_KNOWN


def test_known_but_anomalous_routes_to_review(config, gate_on):
    """AC1: 0.998 + known_but_anomalous=true -> PENDING_REVIEW (not closed)."""
    cand = replace(
        load_candidate_fixture("candidate_known_match"), known_but_anomalous=True
    )
    xm = load_crossmatch_fixture("candidate_known_match")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.PENDING_REVIEW
    assert d.reason == "KNOWN_BUT_ANOMALOUS"


def test_probable_tier_not_auto_closed(config, gate_on):
    """AC1: 0.99 (Probable) -> PENDING_REVIEW, not auto-closed."""
    cand = load_candidate_fixture("candidate_known_match")
    xm = replace(
        load_crossmatch_fixture("candidate_known_match"),
        known_object_probability=0.99,
        maximum_identity_tier="PROBABLE",
    )
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.PENDING_REVIEW
    assert d.reason == "INELIGIBLE_COMPLETE_EVIDENCE"
    assert d.eligible is False


def test_artifact_closed(config, gate_on):
    """AC1/R2: P(real) below the artifact threshold -> ARTIFACT_CLOSED."""
    cand = load_candidate_fixture("candidate_artifact")
    xm = load_crossmatch_fixture("candidate_artifact")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.ARTIFACT_CLOSED
    assert d.reason == "ARTIFACT_BELOW_THRESHOLD"


def test_evidence_stale_state_no_escalation(config, gate_on, gate_off):
    """AC1: EVIDENCE_STALE -> EVIDENCE_STALE; never escalated, any gate."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(
        load_crossmatch_fixture("candidate_p0_anomaly"),
        evidence_state="EVIDENCE_STALE",
    )
    for gate in (gate_on, gate_off):
        d = _decide(cand, xm, config, gate)
        assert d.next_state is CandidateState.EVIDENCE_STALE
        assert d.reason == "EVIDENCE_STALE_TERMINAL"


def test_stale_caps_route_to_evidence_stale(config, gate_on):
    """AC1/R6: B.1 caps reached on an incomplete candidate -> EVIDENCE_STALE."""
    cand = load_candidate_fixture("candidate_stale_eligible")
    xm = load_crossmatch_fixture("candidate_stale_eligible")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.EVIDENCE_STALE
    assert d.reason == "STALE_ATTEMPTS_REACHED:attempts=3"


def test_incomplete_within_caps(config, gate_on):
    """AC1: INCOMPLETE_EVIDENCE within caps stays INCOMPLETE_EVIDENCE."""
    cand = load_candidate_fixture("candidate_incomplete_evidence")
    xm = load_crossmatch_fixture("candidate_incomplete_evidence")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.INCOMPLETE_EVIDENCE
    assert d.reason == "EVIDENCE_INCOMPLETE"
    assert d.stale.is_stale is False


def test_gate_on_eligible_pending_review(config, gate_on):
    """AC1/R8: gate ON eligible -> PENDING_REVIEW, never auto-confirmed."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.PENDING_REVIEW
    assert d.reason == "ELIGIBLE_GATE_ON"
    assert d.eligible is True


def test_gate_off_eligible_auto_confirmed(config, gate_off):
    """AC1/R8: gate OFF with valid approvals, eligible -> AUTO_CONFIRMED."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = _decide(cand, xm, config, gate_off)
    assert d.next_state is CandidateState.AUTO_CONFIRMED_UNIDENTIFIED
    assert d.reason == "ELIGIBLE_GATE_OFF"
    assert d.eligible is True


def test_gate_off_ineligible_incomplete(gate_off_config, gate_off):
    """AC1: gate OFF valid approvals ineligible -> INCOMPLETE_EVIDENCE."""
    cand = replace(
        load_candidate_fixture("candidate_p0_anomaly"),
        scores=ScoreBlock(real_probability=0.90, anomaly_score=0.95),
    )
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = _decide(cand, xm, gate_off_config, gate_off)
    assert d.next_state is CandidateState.INCOMPLETE_EVIDENCE
    assert d.reason == "INELIGIBLE_GATE_OFF"
    assert d.eligible is False
    assert d.ineligibility_reasons  # non-empty: the failing condition(s)


def test_gate_on_ineligible_pending_review(config, gate_on):
    """Same ineligible candidate under gate ON queues for human review."""
    cand = replace(
        load_candidate_fixture("candidate_p0_anomaly"),
        scores=ScoreBlock(real_probability=0.90, anomaly_score=0.95),
    )
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.PENDING_REVIEW
    assert d.reason == "INELIGIBLE_COMPLETE_EVIDENCE"


def test_sso_screen_unavailable(config, gate_on):
    """AC1/R2: SCREENING_UNAVAILABLE blocks the unidentified route."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(
        load_crossmatch_fixture("candidate_p0_anomaly"),
        solar_system_screen="SCREENING_UNAVAILABLE",
    )
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.INCOMPLETE_EVIDENCE
    assert d.reason == "SSO_SCREEN_UNAVAILABLE"


def test_nonterminal_queries(config, gate_on):
    """Parent 3.7 cond. 2: required queries not terminal -> incomplete."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(
        load_crossmatch_fixture("candidate_p0_anomaly"),
        required_queries_terminal=False,
    )
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.INCOMPLETE_EVIDENCE
    assert d.reason == "REQUIRED_QUERIES_NOT_TERMINAL"


def test_coverage_below_floor(config, gate_on):
    """Parent 3.7 cond. 3: coverage utility below 0.80 -> incomplete."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = replace(
        load_crossmatch_fixture("candidate_p0_anomaly"), coverage_utility=0.75
    )
    d = _decide(cand, xm, config, gate_on)
    assert d.next_state is CandidateState.INCOMPLETE_EVIDENCE
    assert d.reason == "COVERAGE_BELOW_FLOOR"