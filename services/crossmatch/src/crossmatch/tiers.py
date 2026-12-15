"""Identity tiers and evidence states (parent section 3.7, Phase 1 Appendix B.5).

Authoritative tier thresholds, fixed globally and NOT configurable by any
module (Phase 1 Appendix B.5):

    Confirmed  P_identity >= 0.995
    Probable   0.90 <= P_identity < 0.995
    Ambiguous  0.10 <= P_identity < 0.90
    No-match   P_identity < 0.10

Auto-close requires the global known-posterior threshold 0.995. Boundary
tests at 0.10, 0.90 and 0.995 are mandatory (AC4).

The overall ``EvidenceState`` enum is the Phase 1 section 4.2 enum, which is
distinct from the per-catalog ``CoverageState`` enum in parent section 3.7.
Mapping (requirement R5, documented in README.md):

    any catalog QUERY_FAILED                      -> QUERY_FAILED
    any non-terminal state, STALE_SNAPSHOT,
      or coverage_utility < floor                 -> INCOMPLETE_EVIDENCE
    otherwise                                     -> COMPLETE

EVIDENCE_STALE requires retry-count/age caps (Phase 1 Appendix B.1) tracked
by the enrichment orchestrator, which does not exist in this scaffold; it is
therefore unreachable here and recorded in TODO.md. IN_PROGRESS and RETRYING
belong to the async enrichment path, also out of scaffold scope.
"""

from __future__ import annotations

import enum

from crossmatch.adapter_protocol import CoverageState, TERMINAL_COVERAGE_STATES


class IdentityTier(str, enum.Enum):
    """Global identity tier (parent section 3.7)."""

    CONFIRMED = "CONFIRMED"
    PROBABLE = "PROBABLE"
    AMBIGUOUS = "AMBIGUOUS"
    NO_MATCH = "NO_MATCH"


#: Ordered weakest to strongest; used for maximum-tier aggregation.
TIER_ORDER: tuple[IdentityTier, ...] = (
    IdentityTier.NO_MATCH,
    IdentityTier.AMBIGUOUS,
    IdentityTier.PROBABLE,
    IdentityTier.CONFIRMED,
)


class EvidenceState(str, enum.Enum):
    """Phase 1 section 4.2 evidence-state enum (verbatim)."""

    COMPLETE = "COMPLETE"
    IN_PROGRESS = "IN_PROGRESS"
    RETRYING = "RETRYING"
    QUERY_FAILED = "QUERY_FAILED"
    INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
    EVIDENCE_STALE = "EVIDENCE_STALE"


# Fixed boundaries - parent section 3.7 / Phase 1 Appendix B.5. Do not make
# these configurable; no module-local tier may redefine them.
TIER_CONFIRMED = 0.995
TIER_PROBABLE = 0.90
TIER_AMBIGUOUS = 0.10


def assign_identity_tier(posterior: float) -> IdentityTier:
    """Map a known-object posterior to its global identity tier.

    Boundaries are inclusive at the lower edge of each band: exactly 0.10 is
    AMBIGUOUS, exactly 0.90 is PROBABLE, exactly 0.995 is CONFIRMED.
    """
    if not 0.0 <= posterior <= 1.0:
        raise ValueError(f"posterior must be in [0, 1], got {posterior}")
    if posterior >= TIER_CONFIRMED:
        return IdentityTier.CONFIRMED
    if posterior >= TIER_PROBABLE:
        return IdentityTier.PROBABLE
    if posterior >= TIER_AMBIGUOUS:
        return IdentityTier.AMBIGUOUS
    return IdentityTier.NO_MATCH


def max_tier(tiers: list[IdentityTier]) -> IdentityTier:
    """Highest tier in the list; NO_MATCH when empty."""
    best = IdentityTier.NO_MATCH
    for tier in tiers:
        if TIER_ORDER.index(tier) > TIER_ORDER.index(best):
            best = tier
    return best


def assign_evidence_state(
    coverage_states: list[CoverageState],
    coverage_utility: float,
    utility_floor: float,
) -> EvidenceState:
    """Map per-catalog coverage states to the Phase 1 section 4.2 enum."""
    if not coverage_states:
        return EvidenceState.INCOMPLETE_EVIDENCE
    if any(state is CoverageState.QUERY_FAILED for state in coverage_states):
        return EvidenceState.QUERY_FAILED
    non_terminal = [s for s in coverage_states if s not in TERMINAL_COVERAGE_STATES]
    if non_terminal:
        return EvidenceState.INCOMPLETE_EVIDENCE
    if any(state is CoverageState.STALE_SNAPSHOT for state in coverage_states):
        return EvidenceState.INCOMPLETE_EVIDENCE
    if coverage_utility < utility_floor:
        return EvidenceState.INCOMPLETE_EVIDENCE
    return EvidenceState.COMPLETE