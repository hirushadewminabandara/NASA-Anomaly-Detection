"""ASTRA Phase 1 catalog cross-match service.

Fixture-backed Bayesian catalog cross-match per parent architecture
section 3.7 and PHASE1_SPECIFICATION section 3. No network access:
all catalog evidence comes from recorded fixtures (PHASE1_SPECIFICATION
section 3: "Recorded fixtures are authoritative in tests").
"""

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogAdapter,
    CatalogMatch,
    CatalogQueryResult,
    CoverageState,
    Hypothesis,
    Morphology,
    PositionCovariance,
    QueryConstraints,
)
from crossmatch.engine import CandidateRecord, CrossMatchResult, crossmatch_candidate, load_candidate
from crossmatch.tiers import EvidenceState, IdentityTier

__version__ = "0.1.0"

__all__ = [
    "CandidatePosition",
    "CandidateRecord",
    "CatalogAdapter",
    "CatalogMatch",
    "CatalogQueryResult",
    "CoverageState",
    "CrossMatchResult",
    "EvidenceState",
    "Hypothesis",
    "IdentityTier",
    "Morphology",
    "PositionCovariance",
    "QueryConstraints",
    "__version__",
    "crossmatch_candidate",
    "load_candidate",
]