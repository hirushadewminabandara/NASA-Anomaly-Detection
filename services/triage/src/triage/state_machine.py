"""Candidate state machine - parent section 2.9 + Phase 1 Appendix B.1.

Phase 1-limited state set (task R5):

    INGESTED, ENRICHING, AUTO_CLOSED_KNOWN, ARTIFACT_CLOSED,
    INCOMPLETE_EVIDENCE, PENDING_REVIEW, AUTO_CONFIRMED_UNIDENTIFIED,
    EVIDENCE_STALE

Legal edges and their provenance:

- INGESTED -> ENRICHING                     (section 2.9)
- ENRICHING -> AUTO_CLOSED_KNOWN            (section 2.9: known posterior >= 0.995)
- ENRICHING -> ARTIFACT_CLOSED              (section 2.9: artifact policy passed)
- ENRICHING -> INCOMPLETE_EVIDENCE          (section 2.9: query/coverage/screen incomplete)
- ENRICHING -> PENDING_REVIEW               (section 2.9: eligible and gate ON)
- ENRICHING -> AUTO_CONFIRMED_UNIDENTIFIED  (section 2.9: eligible and approved autonomous policy;
                                             Phase 1 name per section 2.2 data flow and B.2)
- ENRICHING -> EVIDENCE_STALE               (Appendix B.1: retry or age cap reached)
- INCOMPLETE_EVIDENCE -> ENRICHING          (section 2.9: dependency recovery or new evidence)
- INCOMPLETE_EVIDENCE -> EVIDENCE_STALE     (Appendix B.1: cap reached while incomplete)

EVIDENCE_STALE is terminal for automation (Appendix B.1): re-enrichment
creates a NEW assertion version instead of mutating the stale one (see
triage.stale.request_reenrichment), so no outgoing edge exists. The full
section 2.9 machine continues past this limited set (PENDING_REVIEW ->
IN_REVIEW, etc.); those states belong to the review module and are out of
Phase 1 scope (recorded in TODO.md).

AUTO_CLOSED_KNOWN has no outgoing edge in the limited set, which makes the
task-mandated "AUTO_CLOSED_KNOWN cannot transition to CONFIRMED_UNIDENTIFIED"
hold structurally.
"""

from __future__ import annotations

import enum


class CandidateState(str, enum.Enum):
    INGESTED = "INGESTED"
    ENRICHING = "ENRICHING"
    AUTO_CLOSED_KNOWN = "AUTO_CLOSED_KNOWN"
    ARTIFACT_CLOSED = "ARTIFACT_CLOSED"
    INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
    PENDING_REVIEW = "PENDING_REVIEW"
    AUTO_CONFIRMED_UNIDENTIFIED = "AUTO_CONFIRMED_UNIDENTIFIED"
    EVIDENCE_STALE = "EVIDENCE_STALE"


class InvalidTransitionError(ValueError):
    """Raised when a requested transition is not in the legal edge set."""


#: Legal edges of the Phase 1-limited machine (see module docstring).
LEGAL_TRANSITIONS: dict[CandidateState, frozenset[CandidateState]] = {
    CandidateState.INGESTED: frozenset({CandidateState.ENRICHING}),
    CandidateState.ENRICHING: frozenset({
        CandidateState.AUTO_CLOSED_KNOWN,
        CandidateState.ARTIFACT_CLOSED,
        CandidateState.INCOMPLETE_EVIDENCE,
        CandidateState.PENDING_REVIEW,
        CandidateState.AUTO_CONFIRMED_UNIDENTIFIED,
        CandidateState.EVIDENCE_STALE,
    }),
    CandidateState.INCOMPLETE_EVIDENCE: frozenset({
        CandidateState.ENRICHING,
        CandidateState.EVIDENCE_STALE,
    }),
    CandidateState.AUTO_CLOSED_KNOWN: frozenset(),
    CandidateState.ARTIFACT_CLOSED: frozenset(),
    CandidateState.PENDING_REVIEW: frozenset(),
    CandidateState.AUTO_CONFIRMED_UNIDENTIFIED: frozenset(),
    CandidateState.EVIDENCE_STALE: frozenset(),
}

#: States with no outgoing edge in the limited set.
TERMINAL_STATES: frozenset[CandidateState] = frozenset(
    state for state, targets in LEGAL_TRANSITIONS.items() if not targets
)


def validate_transition(current: CandidateState | str, target: CandidateState | str) -> None:
    """Raise InvalidTransitionError unless ``current -> target`` is legal."""
    cur = CandidateState(current)
    tgt = CandidateState(target)
    if tgt not in LEGAL_TRANSITIONS[cur]:
        raise InvalidTransitionError(
            f"illegal candidate transition {cur.value} -> {tgt.value}"
        )


def is_legal_transition(current: CandidateState | str, target: CandidateState | str) -> bool:
    try:
        validate_transition(current, target)
    except (InvalidTransitionError, ValueError):
        return False
    return True


def is_terminal(state: CandidateState | str) -> bool:
    return CandidateState(state) in TERMINAL_STATES