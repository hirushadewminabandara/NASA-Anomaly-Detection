"""Report state machine - parent §2.9 chain + §9.3 two-step sign-off discipline.

States and legal transitions (PHASE2_REPORTING_SCOPE.md D7):

    DRAFT -> REVIEWER_SIGNED -> PI_SIGNED -> APPROVED -> SUBMITTING
          -> ACKNOWLEDGED / FAILED / UNKNOWN
    FAILED  -> APPROVED   (corrected package AND renewed approval)
    UNKNOWN -> ACKNOWLEDGED (receipt found) | APPROVED (proven not submitted)
    REVIEWER_SIGNED / PI_SIGNED / APPROVED -> NEEDS_REREVIEW (stale evidence)
    NEEDS_REREVIEW -> REVIEWER_SIGNED (current evidence re-accepted)
                    | DRAFT (report edited; §9.3.3)
    ACKNOWLEDGED is terminal.

Submission semantics (§2.6): SUBMITTING requires APPROVED and a
NOT_SUBMITTED registry block - a report that already went out is NEVER
blindly resubmitted; UNKNOWN is reconciled first (correlation ID / internal
designation / target-data-tag / filename). The submission adapter here is
fixture-backed and simulated (D11) - no network, no real registry.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .models import Report, ReportStatus


class InvalidTransitionError(ValueError):
    """Raised on an illegal state transition or a failed transition gate."""

    def __init__(self, message: str, from_state: str | None = None,
                 to_state: str | None = None) -> None:
        super().__init__(message)
        self.from_state = from_state
        self.to_state = to_state


LEGAL_TRANSITIONS: dict[ReportStatus, tuple[ReportStatus, ...]] = {
    ReportStatus.DRAFT: (ReportStatus.REVIEWER_SIGNED,),
    ReportStatus.REVIEWER_SIGNED: (
        ReportStatus.PI_SIGNED, ReportStatus.NEEDS_REREVIEW, ReportStatus.DRAFT,
    ),
    ReportStatus.PI_SIGNED: (
        ReportStatus.APPROVED, ReportStatus.NEEDS_REREVIEW, ReportStatus.DRAFT,
    ),
    ReportStatus.APPROVED: (
        ReportStatus.SUBMITTING, ReportStatus.NEEDS_REREVIEW, ReportStatus.DRAFT,
    ),
    ReportStatus.SUBMITTING: (
        ReportStatus.ACKNOWLEDGED, ReportStatus.FAILED, ReportStatus.UNKNOWN,
    ),
    ReportStatus.ACKNOWLEDGED: (),
    ReportStatus.FAILED: (ReportStatus.APPROVED,),
    ReportStatus.UNKNOWN: (ReportStatus.ACKNOWLEDGED, ReportStatus.APPROVED),
    ReportStatus.NEEDS_REREVIEW: (ReportStatus.REVIEWER_SIGNED, ReportStatus.DRAFT),
}


def legal_transitions(state: ReportStatus) -> tuple[ReportStatus, ...]:
    return LEGAL_TRANSITIONS[state]


def is_terminal(state: ReportStatus) -> bool:
    return not LEGAL_TRANSITIONS[state]


def validate_transition(report: Report, to: ReportStatus) -> None:
    current = report.status
    if to not in LEGAL_TRANSITIONS[current]:
        raise InvalidTransitionError(
            f"illegal transition {current.value} -> {to.value}",
            from_state=current.value, to_state=to.value,
        )


def transition(report: Report, to: ReportStatus) -> None:
    """Validate + apply a transition. Callers own the preconditions (sign-off
    freshness, submission gates) - this guards the state graph itself."""
    validate_transition(report, to)
    report.status = to


# ---------------------------------------------------------------- submission


@dataclass(frozen=True)
class SubmissionOutcome:
    """Fixture-backed simulated registry response (D11)."""

    acknowledged: bool
    failed: bool
    ambiguous: bool
    receipt_uri: str | None = None
    registry_report_id: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def submit(
    report: Report,
    behavior: str = "acknowledge",
    *,
    submitted_at: str | None = None,
    acknowledged_at: str | None = None,
    receipt_uri: str | None = None,
    registry_report_id: str | None = None,
) -> SubmissionOutcome:
    """APPROVED -> SUBMITTING -> ACKNOWLEDGED / FAILED / UNKNOWN (§2.9).

    ``behavior`` selects the simulated registry response: ``acknowledge``
    (authoritative receipt), ``fail`` (definitive failure), ``ambiguous``
    (timeout/ambiguous -> UNKNOWN, reconcile first). Timestamps are
    injectable for deterministic tests; defaults are wall clock.
    """
    if behavior not in ("acknowledge", "fail", "ambiguous"):
        raise ValueError(f"unknown submission behavior {behavior!r}")
    if report.status is not ReportStatus.APPROVED:
        raise InvalidTransitionError(
            "submission requires APPROVED status", from_state=report.status.value
        )
    if report.registry_submission.state not in ("NOT_SUBMITTED", "FAILED"):
        # A definitive FAILED submission may be retried after re-approval
        # (§2.9); SUBMITTING/ACKNOWLEDGED/UNKNOWN must NEVER be blindly
        # resubmitted - UNKNOWN is reconciled first (§2.6).
        raise InvalidTransitionError(
            "report already submitted - reconcile first, never blind duplicate "
            "(§2.6)", from_state=report.status.value,
        )
    if report.sign_off.reviewer is None or report.sign_off.pi_approver is None:
        raise InvalidTransitionError(
            "submission requires both sign-offs (§9.3.4)",
            from_state=report.status.value,
        )

    transition(report, ReportStatus.SUBMITTING)
    report.registry_submission.state = "SUBMITTING"
    report.registry_submission.submitted_at = submitted_at or _utc_now_iso()

    if behavior == "acknowledge":
        transition(report, ReportStatus.ACKNOWLEDGED)
        report.registry_submission.state = "ACKNOWLEDGED"
        report.registry_submission.acknowledged_at = acknowledged_at or _utc_now_iso()
        report.registry_submission.receipt_uri = receipt_uri
        return SubmissionOutcome(True, False, False, receipt_uri, registry_report_id)
    if behavior == "fail":
        transition(report, ReportStatus.FAILED)
        report.registry_submission.state = "FAILED"
        return SubmissionOutcome(False, True, False)
    transition(report, ReportStatus.UNKNOWN)
    report.registry_submission.state = "UNKNOWN"
    return SubmissionOutcome(False, False, True)


def reconcile_unknown(
    report: Report,
    *,
    receipt_found: bool,
    current_package_sha256: str | None = None,
    receipt_uri: str | None = None,
    acknowledged_at: str | None = None,
) -> ReportStatus:
    """§2.6 / §9.4 reconciliation of an UNKNOWN submission.

    - ``receipt_found=True``: the exact package is present in the registry ->
      store its receipt, UNKNOWN -> ACKNOWLEDGED.
    - ``receipt_found=False``: proven not submitted -> retry requires FRESH
      approval (a PI sign-off for the current package hash); UNKNOWN ->
      APPROVED. A stale/missing fresh approval raises.
    """
    if report.status is not ReportStatus.UNKNOWN:
        raise InvalidTransitionError(
            "reconciliation applies to UNKNOWN submissions only",
            from_state=report.status.value,
        )
    if receipt_found:
        transition(report, ReportStatus.ACKNOWLEDGED)
        report.registry_submission.state = "ACKNOWLEDGED"
        report.registry_submission.acknowledged_at = acknowledged_at or _utc_now_iso()
        report.registry_submission.receipt_uri = receipt_uri
        return ReportStatus.ACKNOWLEDGED
    # Proven not submitted: fresh PI approval required before retry.
    signed = report.sign_off.pi_signed_package_sha256
    if current_package_sha256 is None or signed != current_package_sha256:
        raise InvalidTransitionError(
            "proven-not-submitted retry requires a fresh PI sign-off for the "
            "current package_sha256 (§9.3.4)", from_state=report.status.value,
        )
    transition(report, ReportStatus.APPROVED)
    report.registry_submission.state = "NOT_SUBMITTED"
    report.registry_submission.submitted_at = None
    report.registry_submission.acknowledged_at = None
    return ReportStatus.APPROVED