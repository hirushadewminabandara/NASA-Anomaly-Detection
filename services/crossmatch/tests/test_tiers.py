"""Identity-tier and evidence-state tests (parent 3.7 tiers, Phase 1 4.2 enum).

Boundary semantics are inclusive at the lower edge of each band: exactly
0.10 is AMBIGUOUS, exactly 0.90 is PROBABLE, exactly 0.995 is CONFIRMED.
"""

from __future__ import annotations

import pytest

from crossmatch.adapter_protocol import CoverageState
from crossmatch.tiers import (
    EvidenceState,
    IdentityTier,
    assign_evidence_state,
    assign_identity_tier,
    max_tier,
)


def test_tier_boundaries_inclusive_lower_edge():
    assert assign_identity_tier(0.0) is IdentityTier.NO_MATCH
    assert assign_identity_tier(0.0999) is IdentityTier.NO_MATCH
    assert assign_identity_tier(0.10) is IdentityTier.AMBIGUOUS
    assert assign_identity_tier(0.5) is IdentityTier.AMBIGUOUS
    assert assign_identity_tier(0.8999) is IdentityTier.AMBIGUOUS
    assert assign_identity_tier(0.90) is IdentityTier.PROBABLE
    assert assign_identity_tier(0.9949) is IdentityTier.PROBABLE
    assert assign_identity_tier(0.995) is IdentityTier.CONFIRMED
    assert assign_identity_tier(1.0) is IdentityTier.CONFIRMED


def test_tier_rejects_out_of_range_posterior():
    with pytest.raises(ValueError):
        assign_identity_tier(-0.01)
    with pytest.raises(ValueError):
        assign_identity_tier(1.5)


def test_max_tier_ordering():
    assert max_tier([]) is IdentityTier.NO_MATCH
    assert max_tier([IdentityTier.NO_MATCH]) is IdentityTier.NO_MATCH
    assert (
        max_tier([IdentityTier.NO_MATCH, IdentityTier.AMBIGUOUS, IdentityTier.NO_MATCH])
        is IdentityTier.AMBIGUOUS
    )
    assert (
        max_tier([IdentityTier.AMBIGUOUS, IdentityTier.PROBABLE, IdentityTier.AMBIGUOUS])
        is IdentityTier.PROBABLE
    )
    assert (
        max_tier([IdentityTier.PROBABLE, IdentityTier.CONFIRMED, IdentityTier.AMBIGUOUS])
        is IdentityTier.CONFIRMED
    )
    assert max_tier([IdentityTier.CONFIRMED]) is IdentityTier.CONFIRMED


def test_evidence_state_complete():
    states = [CoverageState.MATCHED] * 6
    assert assign_evidence_state(states, 1.0, 0.80) is EvidenceState.COMPLETE
    assert (
        assign_evidence_state(states, 0.80, 0.80) is EvidenceState.COMPLETE
    )  # floor is inclusive


def test_evidence_state_incomplete_on_low_utility():
    states = [CoverageState.NO_MATCH_WITHIN_COVERAGE] * 6
    assert (
        assign_evidence_state(states, 0.5, 0.80) is EvidenceState.INCOMPLETE_EVIDENCE
    )


def test_evidence_state_query_failed_dominates():
    states = [CoverageState.MATCHED, CoverageState.QUERY_FAILED] + [
        CoverageState.NO_MATCH_WITHIN_COVERAGE
    ] * 4
    # Even with full utility, a QUERY_FAILED catalog forces QUERY_FAILED.
    assert assign_evidence_state(states, 1.0, 0.80) is EvidenceState.QUERY_FAILED


def test_evidence_state_non_terminal_incomplete():
    states = [CoverageState.MATCHED] * 5 + [CoverageState.NOT_QUERIED]
    assert assign_evidence_state(states, 1.0, 0.80) is EvidenceState.INCOMPLETE_EVIDENCE


def test_evidence_state_stale_snapshot_incomplete():
    states = [CoverageState.MATCHED] * 5 + [CoverageState.STALE_SNAPSHOT]
    assert assign_evidence_state(states, 1.0, 0.80) is EvidenceState.INCOMPLETE_EVIDENCE


def test_evidence_state_empty_is_incomplete():
    assert assign_evidence_state([], 1.0, 0.80) is EvidenceState.INCOMPLETE_EVIDENCE