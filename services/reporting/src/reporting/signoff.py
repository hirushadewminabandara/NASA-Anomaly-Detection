"""Two-step sign-off discipline (§9.3, D8): reviewer signs the evidence hash,
PI signs the package hash; BOTH are required before APPROVED.

Sign-off RECORDS are sidecars (statement, signed_at, role) mirroring the §4.7
``report_signoffs`` columns; they are NOT part of the report document, so
statements/timestamps never perturb ``package_sha256``. The §4.6 ``sign_off``
block holds exactly the four document fields.

Stale detection: the reviewer signs the candidate's CURRENT ``evidence_hash``;
the PI signs the CURRENT canonical ``package_sha256``. Signing a superseded
hash raises :class:`StaleSignOffError`; if the evidence hash changes after a
signature, :func:`mark_stale` moves the report to NEEDS_REREVIEW (§2.9
candidate-side precedent, §3.7-rule-6 re-review discipline).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .models import Report, ReportStatus
from .state_machine import InvalidTransitionError, transition


class StaleSignOffError(ValueError):
    """Raised when a sign-off targets a superseded evidence/package hash."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class ReviewerSignOff:
    signer_subject: str
    signer_role: str
    signed_evidence_hash: str
    statement: str
    signed_at: str


@dataclass(frozen=True)
class PiSignOff:
    signer_subject: str
    signer_role: str
    signed_package_sha256: str
    statement: str
    signed_at: str


def _require_text(value: str | None, name: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"sign-off requires a non-empty {name}")
    return value


def reviewer_sign(
    report: Report,
    subject: str,
    statement: str,
    current_evidence_hash: str,
    *,
    signed_at: str | None = None,
) -> ReviewerSignOff:
    """DRAFT -> REVIEWER_SIGNED. The reviewer signs the candidate's current
    ``evidence_hash``; a mismatch raises :class:`StaleSignOffError`."""
    subject = _require_text(subject, "signer subject")
    statement = _require_text(statement, "statement")
    if current_evidence_hash != report.evidence_hash:
        raise StaleSignOffError(
            "reviewer sign-off targets a superseded evidence_hash "
            f"(signed {current_evidence_hash!r}, current {report.evidence_hash!r})"
        )
    transition(report, ReportStatus.REVIEWER_SIGNED)
    report.sign_off.reviewer = subject
    report.sign_off.reviewer_signed_evidence_hash = current_evidence_hash
    return ReviewerSignOff(
        signer_subject=subject,
        signer_role="reviewer",
        signed_evidence_hash=current_evidence_hash,
        statement=statement,
        signed_at=signed_at or _utc_now_iso(),
    )


def pi_sign(
    report: Report,
    subject: str,
    statement: str,
    current_package_sha256: str,
    *,
    signed_at: str | None = None,
) -> PiSignOff:
    """REVIEWER_SIGNED -> PI_SIGNED. The PI signs the current canonical
    ``package_sha256`` (the document with PI fields nulled, D3). The package
    must be finalized first (export/preview, §2.6); a superseded hash raises
    :class:`StaleSignOffError`."""
    subject = _require_text(subject, "signer subject")
    statement = _require_text(statement, "statement")
    if report.package_sha256 is None:
        raise InvalidTransitionError(
            "package not finalized - run the export/preview step first (§2.6)",
            from_state=report.status.value,
        )
    if current_package_sha256 != report.package_sha256:
        raise StaleSignOffError(
            "PI sign-off targets a superseded package_sha256 "
            f"(signed {current_package_sha256!r}, current {report.package_sha256!r})"
        )
    if report.sign_off.reviewer is None:
        raise InvalidTransitionError(
            "reviewer sign-off required first (§9.3)",
            from_state=report.status.value,
        )
    transition(report, ReportStatus.PI_SIGNED)
    report.sign_off.pi_approver = subject
    report.sign_off.pi_signed_package_sha256 = current_package_sha256
    return PiSignOff(
        signer_subject=subject,
        signer_role="pi",
        signed_package_sha256=current_package_sha256,
        statement=statement,
        signed_at=signed_at or _utc_now_iso(),
    )


def approve(report: Report) -> None:
    """PI_SIGNED -> APPROVED: BOTH sign-offs present AND fresh (§9.3.4)."""
    if report.sign_off.reviewer is None or (
        report.sign_off.reviewer_signed_evidence_hash != report.evidence_hash
    ):
        raise StaleSignOffError(
            "reviewer sign-off missing or stale - evidence_hash changed "
            "after signing (§3.7 rule 6)"
        )
    if report.sign_off.pi_approver is None or (
        report.sign_off.pi_signed_package_sha256 != report.package_sha256
    ):
        raise StaleSignOffError(
            "PI sign-off missing or stale - package_sha256 changed after signing"
        )
    transition(report, ReportStatus.APPROVED)


def check_evidence_fresh(report: Report, current_evidence_hash: str) -> bool:
    """True when the reviewer's signed hash still matches the candidate."""
    return report.sign_off.reviewer_signed_evidence_hash == current_evidence_hash


def reapprove_failed(report: Report) -> None:
    """FAILED -> APPROVED (§2.9: corrected package AND renewed approval).

    Gate: BOTH sign-offs on record must be fresh for the CURRENT hashes
    (reviewer: current ``evidence_hash``; PI: current ``package_sha256``).
    A corrected package produces a new ``package_sha256``, so a stale PI
    signature fails this check - the corrected-package path re-enters the
    full sign-off cycle (DRAFT -> REVIEWER_SIGNED -> PI_SIGNED -> APPROVED)
    as a new report version; this transition covers renewed approval of the
    SAME package after a definitive submission failure.
    """
    from .state_machine import InvalidTransitionError, transition

    if report.status is not ReportStatus.FAILED:
        raise InvalidTransitionError(
            "re-approval applies to FAILED reports only",
            from_state=report.status.value,
        )
    if report.sign_off.reviewer is None or (
        report.sign_off.reviewer_signed_evidence_hash != report.evidence_hash
    ):
        raise StaleSignOffError("reviewer sign-off stale for re-approval")
    if report.sign_off.pi_approver is None or (
        report.sign_off.pi_signed_package_sha256 != report.package_sha256
    ):
        raise StaleSignOffError(
            "PI sign-off stale for re-approval - a corrected package produces "
            "a new package_sha256; re-enter the full sign-off cycle as a new "
            "report version (§2.9)"
        )
    transition(report, ReportStatus.APPROVED)


def mark_stale(report: Report) -> None:
    """Evidence hash changed after signing -> NEEDS_REREVIEW (D7/D8)."""
    if report.status in (ReportStatus.REVIEWER_SIGNED, ReportStatus.PI_SIGNED,
                         ReportStatus.APPROVED):
        transition(report, ReportStatus.NEEDS_REREVIEW)