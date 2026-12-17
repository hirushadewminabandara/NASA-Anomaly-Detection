"""State-machine tests (R5/AC6): legal transitions, invalid rejected,
submission gates, UNKNOWN reconciliation (§2.6/§9.4)."""

from __future__ import annotations

import pytest

from reporting.models import ReportStatus
from reporting.signoff import approve, pi_sign, reviewer_sign
from reporting.state_machine import (
    LEGAL_TRANSITIONS,
    InvalidTransitionError,
    is_terminal,
    legal_transitions,
    reconcile_unknown,
    submit,
    transition,
    validate_transition,
)

ALL_STATES = list(ReportStatus)


def _approved_report(report):
    """Drive a finalized report to APPROVED (helper for gate tests)."""
    reviewer_sign(report, "rev@example.org", "evidence reviewed",
                  report.evidence_hash, signed_at="2026-12-17T00:00:00.000Z")
    pi_sign(report, "pi@example.org", "package approved",
            report.package_sha256, signed_at="2026-12-17T00:00:00.000Z")
    approve(report)
    return report


@pytest.mark.parametrize("from_state,to_state", [
    (f, t) for f, ts in LEGAL_TRANSITIONS.items() for t in ts
])
def test_every_legal_transition_applies(report, from_state, to_state):
    report.status = from_state
    validate_transition(report, to_state)
    transition(report, to_state)
    assert report.status is to_state


@pytest.mark.parametrize("from_state,to_state", [
    (ReportStatus.DRAFT, ReportStatus.PI_SIGNED),
    (ReportStatus.DRAFT, ReportStatus.APPROVED),
    (ReportStatus.DRAFT, ReportStatus.SUBMITTING),
    (ReportStatus.DRAFT, ReportStatus.ACKNOWLEDGED),
    (ReportStatus.REVIEWER_SIGNED, ReportStatus.APPROVED),
    (ReportStatus.PI_SIGNED, ReportStatus.SUBMITTING),
    (ReportStatus.SUBMITTING, ReportStatus.APPROVED),
    (ReportStatus.ACKNOWLEDGED, ReportStatus.DRAFT),
    (ReportStatus.ACKNOWLEDGED, ReportStatus.FAILED),
    (ReportStatus.FAILED, ReportStatus.SUBMITTING),
    (ReportStatus.UNKNOWN, ReportStatus.SUBMITTING),
    (ReportStatus.NEEDS_REREVIEW, ReportStatus.APPROVED),
    (ReportStatus.NEEDS_REREVIEW, ReportStatus.PI_SIGNED),
])
def test_illegal_transitions_raise(report, from_state, to_state):
    report.status = from_state
    with pytest.raises(InvalidTransitionError):
        transition(report, to_state)


def test_acknowledged_is_terminal():
    assert is_terminal(ReportStatus.ACKNOWLEDGED)
    assert legal_transitions(ReportStatus.ACKNOWLEDGED) == ()
    assert not is_terminal(ReportStatus.DRAFT)


def test_submit_requires_approved(report):
    with pytest.raises(InvalidTransitionError, match="requires APPROVED"):
        submit(report)


def test_submit_requires_signoffs(finalized_report):
    finalized_report.status = ReportStatus.APPROVED  # gate bypass for the test
    with pytest.raises(InvalidTransitionError, match="both sign-offs"):
        submit(finalized_report)


def test_submit_acknowledge_flow(finalized_report):
    _approved_report(finalized_report)
    outcome = submit(
        finalized_report, "acknowledge",
        submitted_at="2026-12-17T01:00:00.000Z",
        acknowledged_at="2026-12-17T01:00:05.000Z",
        receipt_uri="s3://registry/receipt/123",
        registry_report_id="TNS-2026-ABV",
    )
    assert outcome.acknowledged and not outcome.failed and not outcome.ambiguous
    assert finalized_report.status is ReportStatus.ACKNOWLEDGED
    assert finalized_report.registry_submission.state == "ACKNOWLEDGED"
    assert finalized_report.registry_submission.submitted_at == "2026-12-17T01:00:00.000Z"
    assert finalized_report.registry_submission.acknowledged_at == "2026-12-17T01:00:05.000Z"
    assert finalized_report.registry_submission.receipt_uri == "s3://registry/receipt/123"


def test_submit_fail_flow(finalized_report):
    _approved_report(finalized_report)
    outcome = submit(finalized_report, "fail")
    assert outcome.failed
    assert finalized_report.status is ReportStatus.FAILED
    assert finalized_report.registry_submission.state == "FAILED"


def test_submit_ambiguous_flow(finalized_report):
    _approved_report(finalized_report)
    outcome = submit(finalized_report, "ambiguous")
    assert outcome.ambiguous
    assert finalized_report.status is ReportStatus.UNKNOWN
    assert finalized_report.registry_submission.state == "UNKNOWN"


def test_no_blind_duplicate_after_acknowledged(finalized_report):
    _approved_report(finalized_report)
    submit(finalized_report, "acknowledge")
    # Even with APPROVED forced (legacy data), the registry gate blocks
    # resubmission after ACKNOWLEDGED (§2.6 - reconcile first).
    finalized_report.status = ReportStatus.APPROVED
    with pytest.raises(InvalidTransitionError, match="never blind duplicate"):
        submit(finalized_report, "acknowledge")


def test_failed_retry_after_reapproval(finalized_report):
    from reporting.signoff import reapprove_failed

    _approved_report(finalized_report)
    submit(finalized_report, "fail")
    assert finalized_report.status is ReportStatus.FAILED
    reapprove_failed(finalized_report)
    assert finalized_report.status is ReportStatus.APPROVED
    outcome = submit(
        finalized_report, "acknowledge",
        submitted_at="2026-12-17T02:00:00.000Z",
        receipt_uri="s3://registry/receipt/456",
    )
    assert outcome.acknowledged
    assert finalized_report.status is ReportStatus.ACKNOWLEDGED
    assert finalized_report.registry_submission.submitted_at == "2026-12-17T02:00:00.000Z"


def test_reconcile_receipt_found(finalized_report):
    _approved_report(finalized_report)
    submit(finalized_report, "ambiguous")
    status = reconcile_unknown(
        finalized_report, receipt_found=True,
        receipt_uri="s3://registry/receipt/789",
        acknowledged_at="2026-12-17T03:00:00.000Z",
    )
    assert status is ReportStatus.ACKNOWLEDGED
    assert finalized_report.registry_submission.receipt_uri == "s3://registry/receipt/789"


def test_reconcile_proven_not_submitted(finalized_report):
    _approved_report(finalized_report)
    submit(finalized_report, "ambiguous")
    status = reconcile_unknown(
        finalized_report, receipt_found=False,
        current_package_sha256=finalized_report.package_sha256,
    )
    assert status is ReportStatus.APPROVED
    assert finalized_report.registry_submission.state == "NOT_SUBMITTED"
    assert finalized_report.registry_submission.submitted_at is None


def test_reconcile_proven_not_submitted_stale_raises(finalized_report):
    _approved_report(finalized_report)
    submit(finalized_report, "ambiguous")
    with pytest.raises(InvalidTransitionError, match="fresh PI sign-off"):
        reconcile_unknown(finalized_report, receipt_found=False,
                          current_package_sha256="0" * 64)


def test_reconcile_wrong_state_raises(finalized_report):
    _approved_report(finalized_report)
    with pytest.raises(InvalidTransitionError, match="UNKNOWN"):
        reconcile_unknown(finalized_report, receipt_found=True)


def test_unknown_behavior_vocabulary(finalized_report):
    _approved_report(finalized_report)
    with pytest.raises(ValueError, match="unknown submission behavior"):
        submit(finalized_report, "maybe")