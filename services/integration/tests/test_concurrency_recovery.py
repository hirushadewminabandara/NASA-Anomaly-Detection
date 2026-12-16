"""Concurrency / recovery tests (task R3, parent sections 8.1/8.3,
Phase 1 Appendix B.1/B.2).

Scenario coverage per the task:

1. B.1 retry/age caps -> EVIDENCE_STALE (terminal for automation; the
   audit event records the stale reason; caps below threshold do not fire).
2. Re-enrichment mints a NEW assertion version (deterministic uuid5
   successor; the stale record is never mutated in place).
3. BFF 409-on-stale-ETag: CITED from the sibling's own suite (the
   integration suite must not duplicate module-internal coverage - task
   R3; services/web is read-only, F3). Verified mechanically here.
4. Adapter checkpoint save/restore + crash-resume: CITED from the
   sibling's own 39-test suite. Verified mechanically here.
5. Chain recovery after stale: STALE_SNAPSHOT catalog + B.1 attempt cap on
   the real injected.fits detection -> triage EVIDENCE_STALE -> assembled
   record (status EVIDENCE_STALE, section 4.2 evidence_stale_reason from
   the decision) -> real zod validation -> review-action-disabled markers
   + determinism across two runs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from triage.models import load_candidate as load_triage_candidate
from triage.stale import request_reenrichment

INTEGRATION_ROOT = Path(__file__).resolve().parents[1]  # services/integration
REPO_ROOT = INTEGRATION_ROOT.parent.parent  # E:\AI PROJECT\NASA (repo root)

BFF_TEST = REPO_ROOT / "services" / "web" / "bff" / "tests" / "reviewActions.test.ts"
BFF_409_TESTS = [
    "409s with the current ETag and candidate on a stale If-Match (AC1, R2)",
    "409s with a reason when the candidate is not PENDING_REVIEW (AC1, R4)",
    "409 IDEMPOTENCY_CONFLICT when the same key carries a different body (AC1, R3)",
    "accepts the parent section 5.3 body fields when present, and 409s them when stale",
]

ADAPTER_TESTS = {
    "test_adapter.py": [
        "test_resume_skips_processed_files",
        "test_reset_clears_checkpoint_and_outputs",
    ],
    "test_checkpoint.py": [
        "test_reset_removes_checkpoint",
        "test_failed_write_keeps_previous_checkpoint_intact",
    ],
}

FRONTEND_STALE_TEST = (
    REPO_ROOT / "services" / "web" / "frontend" / "tests" / "CandidateDetail.test.tsx"
)
FRONTEND_STALE_TEST_NAME = (
    "disables review with an amber note for EVIDENCE_STALE (Phase 1 section 7)"
)


# ---------------------------------------------------------------------------
# 1. B.1 caps -> EVIDENCE_STALE
# ---------------------------------------------------------------------------


def test_b1_attempt_cap_to_evidence_stale(scenario_runner, require_zod):
    """evidence_retry_count == 3 (at cap) with INCOMPLETE_EVIDENCE ->
    EVIDENCE_STALE; the audit event records the cap reason; the record
    carries the reason in its section 4.2 evidence_stale_reason field."""
    a = scenario_runner("stale_snapshot", evidence_retry_count=3)
    assert a.xm_result.evidence_state.value == "INCOMPLETE_EVIDENCE"
    assert a.decision.next_state == "EVIDENCE_STALE"
    assert "STALE_ATTEMPTS_REACHED" in a.decision.transition_reason
    audit = a.decision.to_dict()["audit_event"]
    assert "STALE_ATTEMPTS_REACHED" in audit["transition_reason"]
    assert len(audit["event_hash"]) == 64
    assert a.record["status"] == "EVIDENCE_STALE"
    assert a.record["evidence_stale_reason"] is not None
    assert "STALE_ATTEMPTS_REACHED" in a.record["evidence_stale_reason"]
    assert a.zod_passed is True, a.zod_output

    # EVIDENCE_STALE is terminal for automation: an already-stale evidence
    # state routes via policy step 1 (EVIDENCE_STALE_TERMINAL) and never
    # escalates further; re-running triage on identical inputs reproduces
    # the identical decision record.
    b = scenario_runner("stale_snapshot", crossmatch_evidence_state="EVIDENCE_STALE")
    assert b.decision.next_state == "EVIDENCE_STALE"
    assert b.decision.transition_reason == "EVIDENCE_STALE_TERMINAL"
    a2 = scenario_runner("stale_snapshot", evidence_retry_count=3)
    assert a2.decision.to_dict() == a.decision.to_dict()
    assert a2.record == a.record


def test_b1_age_cap_to_evidence_stale(scenario_runner, require_zod):
    """Age cap variant: last attempt 25 h ago (> 24 h cap) ->
    EVIDENCE_STALE with the age reason."""
    a = scenario_runner("stale_snapshot", evidence_age_hours=25.0)
    assert a.decision.next_state == "EVIDENCE_STALE"
    assert "STALE_AGE_REACHED" in a.decision.transition_reason
    assert a.record["evidence_stale_reason"] is not None
    assert "STALE_AGE_REACHED" in a.record["evidence_stale_reason"]


def test_b1_caps_do_not_fire_below_thresholds(scenario_runner, require_zod):
    """Below both caps (2 attempts, 1 h) the stale transition does not
    fire: incomplete evidence still routes to INCOMPLETE_EVIDENCE."""
    a = scenario_runner("stale_snapshot", evidence_retry_count=2, evidence_age_hours=1.0)
    assert a.decision.next_state == "INCOMPLETE_EVIDENCE"
    assert "STALE" not in a.decision.transition_reason


# ---------------------------------------------------------------------------
# 2. Re-enrichment mints a new assertion version (Appendix B.1)
# ---------------------------------------------------------------------------


def test_reenrichment_mints_new_assertion_version(scenario_runner, require_zod):
    """Re-enrichment creates a NEW assertion version and audit event; the
    stale record is never mutated in place. The successor identity is a
    deterministic uuid5 of (candidate_id, new version) - replays are
    stable."""
    scenario_runner("stale_snapshot", evidence_retry_count=3)  # ensure the chain runs
    a = scenario_runner("stale_snapshot", evidence_retry_count=3)
    stale = load_triage_candidate(a.triage_candidate_path)

    r1 = request_reenrichment(stale)
    r2 = request_reenrichment(stale)

    assert r1.assertion_version == stale.assertion_version + 1
    assert r1.assertion_id == r2.assertion_id  # deterministic successor identity
    assert r1.supersedes_candidate_id == stale.candidate_id
    assert r1.new_state == "ENRICHING"
    assert r1.audit_required is True
    # The stale record is NOT mutated (frozen dataclass; version intact).
    assert stale.assertion_version == 1


# ---------------------------------------------------------------------------
# 3./4. Sibling coverage: cited, not duplicated (task R3)
# ---------------------------------------------------------------------------


def test_bff_409_coverage_is_cited_not_duplicated():
    """Task R3 scenario 3: the BFF 409-on-stale-ETag path is covered by the
    sibling's own suite - cited here (mechanically verified), NOT duplicated
    in the integration suite. services/web is read-only (F3): the BFF tests
    exercise fastify.inject directly (no listener, no network)."""
    assert BFF_TEST.is_file(), f"BFF test file missing: {BFF_TEST}"
    text = BFF_TEST.read_text(encoding="utf-8")
    for name in BFF_409_TESTS:
        assert name in text, f"expected BFF 409-path test missing: {name}"


def test_adapter_checkpoint_coverage_is_cited_not_duplicated():
    """Task R3 scenario 4: checkpoint save/restore + crash-resume are
    covered by the adapter's own 39-test suite - cited here (mechanically
    verified), NOT duplicated. No genuine cross-module gap: the harness
    consumes normalized alerts/detections, not adapter checkpoints."""
    base = REPO_ROOT / "services" / "ingest" / "rapid_replay_adapter" / "tests"
    for fname, names in ADAPTER_TESTS.items():
        p = base / fname
        assert p.is_file(), f"adapter test file missing: {p}"
        text = p.read_text(encoding="utf-8")
        for name in names:
            assert name in text, f"expected adapter test missing: {name}"


# ---------------------------------------------------------------------------
# 5. Chain recovery after stale (full downstream chain on the real detection)
# ---------------------------------------------------------------------------


def test_chain_recovery_after_stale(scenario_runner, require_zod):
    """STALE_SNAPSHOT catalog + B.1 attempt cap on the real injected.fits
    detection -> triage EVIDENCE_STALE -> assembled record -> real zod
    validation -> review-action-disabled markers + determinism across two
    runs. The failure state must still produce a record the web can render
    (AC: zod exit 0)."""
    a = scenario_runner("stale_snapshot", evidence_retry_count=3)

    # Triage outcome (B.1 cap on incomplete evidence).
    assert a.decision.next_state == "EVIDENCE_STALE"
    assert "STALE_ATTEMPTS_REACHED" in a.decision.transition_reason

    # Record: stale status + coherent section 4.2 evidence fields.
    assert a.record["status"] == "EVIDENCE_STALE"
    assert a.record["evidence_state"] == "INCOMPLETE_EVIDENCE"
    assert a.record["evidence_stale_reason"] is not None
    assert "STALE_ATTEMPTS_REACHED" in a.record["evidence_stale_reason"]
    assert a.record["evidence"]["evidence_complete"] is False

    # Review disabled: external reporting is never permitted in Phase 1
    # (B.2), and the web UI disables confirm for EVIDENCE_STALE - the
    # sibling's own frontend test is cited (mechanically verified), not
    # duplicated (services/web is read-only).
    assert a.decision.external_reporting_permitted is False
    assert FRONTEND_STALE_TEST.is_file(), f"frontend test file missing: {FRONTEND_STALE_TEST}"
    assert FRONTEND_STALE_TEST_NAME in FRONTEND_STALE_TEST.read_text(encoding="utf-8")

    # Real zod validation passed (the failure state still renders).
    assert a.zod_passed is True, a.zod_output

    # Determinism: a second identical run produces byte-identical artifacts
    # (fixed run clock; no wall-clock inputs downstream of triage).
    b = scenario_runner("stale_snapshot", evidence_retry_count=3)
    assert json.dumps(b.record, sort_keys=True) == json.dumps(a.record, sort_keys=True)
    assert b.decision.to_dict() == a.decision.to_dict()
