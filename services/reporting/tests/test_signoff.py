"""Two-step sign-off tests (R6/AC7): reviewer signs evidence_hash, PI signs
package_sha256, both required before APPROVED; stale detection (D8)."""

from __future__ import annotations

import pytest

from reporting.models import ReportStatus
from reporting.signoff import (
    StaleSignOffError,
    approve,
    check_evidence_fresh,
    mark_stale,
    pi_sign,
    reapprove_failed,
    reviewer_sign,
)
from reporting.state_machine import InvalidTransitionError

REV = "reviewer@example.org"
PI = "pi@example.org"
STMT_R = "Evidence reviewed; unidentified confirmed."
STMT_P = "Package reviewed and approved for submission."
TS = "2026-12-17T00:00:00.000Z"


def test_reviewer_sign_sets_fields_and_state(report):
    record = reviewer_sign(report, REV, STMT_R, report.evidence_hash, signed_at=TS)
    assert report.status is ReportStatus.REVIEWER_SIGNED
    assert report.sign_off.reviewer == REV
    assert report.sign_off.reviewer_signed_evidence_hash == report.evidence_hash
    # Sidecar record mirrors the §4.7 report_signoffs columns.
    assert record.signer_subject == REV
    assert record.signer_role == "reviewer"
    assert record.signed_evidence_hash == report.evidence_hash
    assert record.statement == STMT_R
    assert record.signed_at == TS
    # The sidecar is NOT part of the document.
    assert "statement" not in report.to_dict()["sign_off"]
    assert "signed_at" not in report.to_dict()["sign_off"]


def test_reviewer_sign_stale_hash_raises(report):
    with pytest.raises(StaleSignOffError, match="superseded evidence_hash"):
        reviewer_sign(report, REV, STMT_R, "f" * 64)


@pytest.mark.parametrize("subject,statement", [
    ("", STMT_R),
    ("   ", STMT_R),
    (REV, ""),
    (REV, "  "),
])
def test_reviewer_sign_rejects_empty_fields(report, subject, statement):
    with pytest.raises(ValueError):
        reviewer_sign(report, subject, statement, report.evidence_hash)


def test_reviewer_sign_twice_raises(report):
    reviewer_sign(report, REV, STMT_R, report.evidence_hash)
    with pytest.raises(InvalidTransitionError):
        reviewer_sign(report, REV, STMT_R, report.evidence_hash)


def test_pi_sign_requires_finalized_package(report):
    reviewer_sign(report, REV, STMT_R, report.evidence_hash)
    with pytest.raises(InvalidTransitionError, match="not finalized"):
        pi_sign(report, PI, STMT_P, "a" * 64)


def test_pi_sign_sets_fields(finalized_report):
    reviewer_sign(finalized_report, REV, STMT_R, finalized_report.evidence_hash)
    record = pi_sign(finalized_report, PI, STMT_P, finalized_report.package_sha256,
                     signed_at=TS)
    assert finalized_report.status is ReportStatus.PI_SIGNED
    assert finalized_report.sign_off.pi_approver == PI
    assert (finalized_report.sign_off.pi_signed_package_sha256
            == finalized_report.package_sha256)
    assert record.signer_role == "pi"
    assert record.signed_package_sha256 == finalized_report.package_sha256


def test_pi_sign_stale_package_raises(finalized_report):
    reviewer_sign(finalized_report, REV, STMT_R, finalized_report.evidence_hash)
    with pytest.raises(StaleSignOffError, match="superseded package_sha256"):
        pi_sign(finalized_report, PI, STMT_P, "b" * 64)


def test_approve_requires_both(finalized_report):
    # PI_SIGNED with the reviewer sign-off missing -> refuse.
    reviewer_sign(finalized_report, REV, STMT_R, finalized_report.evidence_hash)
    pi_sign(finalized_report, PI, STMT_P, finalized_report.package_sha256)
    finalized_report.sign_off.reviewer = None
    finalized_report.sign_off.reviewer_signed_evidence_hash = None
    with pytest.raises(StaleSignOffError, match="reviewer sign-off missing or stale"):
        approve(finalized_report)


def test_approve_full_flow(finalized_report):
    reviewer_sign(finalized_report, REV, STMT_R, finalized_report.evidence_hash)
    pi_sign(finalized_report, PI, STMT_P, finalized_report.package_sha256)
    approve(finalized_report)
    assert finalized_report.status is ReportStatus.APPROVED


def test_approve_stale_evidence_raises(report):
    reviewer_sign(report, REV, STMT_R, report.evidence_hash)
    report.package_sha256 = report.package_sha256_value()
    pi_sign(report, PI, STMT_P, report.package_sha256)
    # Evidence changes after signing (§3.7 rule 6) -> refuse + NEEDS_REREVIEW.
    report.evidence_hash = "c" * 64
    assert not check_evidence_fresh(report, report.evidence_hash)
    with pytest.raises(StaleSignOffError):
        approve(report)
    mark_stale(report)
    assert report.status is ReportStatus.NEEDS_REREVIEW


def test_mark_stale_from_each_signed_state(report):
    for state in (ReportStatus.REVIEWER_SIGNED, ReportStatus.PI_SIGNED,
                  ReportStatus.APPROVED):
        report.status = state
        mark_stale(report)
        assert report.status is ReportStatus.NEEDS_REREVIEW, state
        report.status = ReportStatus.DRAFT  # reset for the next iteration
    report.status = ReportStatus.DRAFT
    mark_stale(report)  # no-op from DRAFT
    assert report.status is ReportStatus.DRAFT


def test_reapprove_failed_gates(finalized_report):
    from reporting.state_machine import submit

    reviewer_sign(finalized_report, REV, STMT_R, finalized_report.evidence_hash)
    pi_sign(finalized_report, PI, STMT_P, finalized_report.package_sha256)
    approve(finalized_report)
    submit(finalized_report, "fail")
    assert finalized_report.status is ReportStatus.FAILED
    reapprove_failed(finalized_report)
    assert finalized_report.status is ReportStatus.APPROVED

    # Stale PI signature (package changed) -> refuse.
    submit(finalized_report, "fail")
    finalized_report.package_sha256 = "d" * 64
    with pytest.raises(StaleSignOffError, match="PI sign-off stale"):
        reapprove_failed(finalized_report)


def test_reapprove_failed_wrong_state(report):
    report.status = ReportStatus.DRAFT
    with pytest.raises(InvalidTransitionError, match="FAILED reports only"):
        reapprove_failed(report)