"""Stale-evidence caps and re-enrichment (task R6, Phase 1 Appendix B.1).

Appendix B.1 (provisional caps, configurable via stale_caps):

- At most ``max_attempts`` (default 3) enrichment attempts per assertion.
- At most ``max_age_hours`` (default 24) since the last attempt.
- QUERY_FAILED or INCOMPLETE_EVIDENCE evidence states transition to
  EVIDENCE_STALE when either cap is reached.
- Re-enrichment creates a NEW assertion version and audit event; it never
  rewrites the stale assertion.

The attempt counter and elapsed time are accepted as input on the candidate
record (Phase 1 section 4.2 fields ``evidence_retry_count`` and
``evidence_last_attempt_at``); this module evaluates them, it does not own
their persistence (persistence is deferred scope, TODO.md).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from triage.config import StaleCaps
from triage.models import CandidateRecord, EvidenceState

#: Evidence states the B.1 caps apply to.
CAP_APPLICABLE_STATES = frozenset({EvidenceState.QUERY_FAILED, EvidenceState.INCOMPLETE_EVIDENCE})

_NAMESPACE = uuid.UUID("6ba7b811-9dad-11d1-80b4-00c04fd430c8")  # deterministic uuid5 base


@dataclass(frozen=True)
class StaleEvaluation:
    is_stale: bool
    reason: str | None
    attempts_used: int
    age_hours: float | None


@dataclass(frozen=True)
class ReenrichmentResult:
    """A new assertion version that supersedes a stale one.

    ``assertion_id`` and ``supersedes_candidate_id`` are the field names
    mandated by the Phase 2 acceptance criteria; the parent section 4.5
    schema carries only candidate_id + assertion_version (recorded as a real
    parent-schema gap in TODO.md).
    """

    assertion_id: str
    assertion_version: int
    supersedes_candidate_id: str
    new_state: str
    audit_required: bool


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp (trailing Z accepted) into aware UTC."""
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_stale(
    *,
    evidence_state: EvidenceState | str,
    evidence_retry_count: int,
    evidence_last_attempt_at: str | None,
    now: datetime,
    caps: StaleCaps,
) -> StaleEvaluation:
    """Evaluate the B.1 caps for one candidate assertion.

    Stale when the evidence state is QUERY_FAILED or INCOMPLETE_EVIDENCE and
    either the attempt cap (>= max_attempts) or the age cap (>= max_age_hours
    since the last attempt) is reached.
    """
    state = EvidenceState(evidence_state)
    if state is EvidenceState.EVIDENCE_STALE:
        # Already terminal; the policy layer handles this before caps.
        return StaleEvaluation(False, None, evidence_retry_count, None)
    if state not in CAP_APPLICABLE_STATES:
        return StaleEvaluation(False, None, evidence_retry_count, None)

    age_hours: float | None = None
    if evidence_last_attempt_at is not None:
        age_hours = (now - parse_timestamp(evidence_last_attempt_at)).total_seconds() / 3600.0

    attempts_hit = evidence_retry_count >= caps.max_attempts
    age_hit = age_hours is not None and age_hours >= caps.max_age_hours

    if attempts_hit and age_hit:
        reason = f"STALE_CAPS_REACHED:attempts={evidence_retry_count},age_hours={age_hours:.3f}"
    elif attempts_hit:
        reason = f"STALE_ATTEMPTS_REACHED:attempts={evidence_retry_count}"
    elif age_hit:
        reason = f"STALE_AGE_REACHED:age_hours={age_hours:.3f}"
    else:
        reason = None

    return StaleEvaluation(
        is_stale=reason is not None,
        reason=reason,
        attempts_used=evidence_retry_count,
        age_hours=age_hours,
    )


def request_reenrichment(
    stale_candidate: CandidateRecord,
    *,
    now: datetime | None = None,
) -> ReenrichmentResult:
    """Create the successor assertion for a stale candidate (Appendix B.1).

    Deterministic: the new assertion_id is a uuid5 derived from the stale
    candidate id and version, so replays of the same stale record produce the
    same successor identity. The stale record is never mutated.
    """
    _ = now or datetime.now(timezone.utc)  # accepted for API symmetry; identity is deterministic
    new_version = stale_candidate.assertion_version + 1
    assertion_id = str(
        uuid.uuid5(_NAMESPACE, f"astra:assertion:{stale_candidate.candidate_id}:v{new_version}")
    )
    return ReenrichmentResult(
        assertion_id=assertion_id,
        assertion_version=new_version,
        supersedes_candidate_id=stale_candidate.candidate_id,
        new_state="ENRICHING",
        audit_required=True,
    )