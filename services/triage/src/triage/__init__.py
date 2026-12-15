"""ASTRA triage service (Phase 1 scaffold).

The policy layer that decides what to do with a cross-match result:
next state, priority (0-1), queue tier (P0-P3), exploration flag, and a
canonically hashed audit event.

Scope (Phase 2 task): consumes services/crossmatch output as-is; does NOT
query catalogs, process images, compute known_object_probability, write to
PostgreSQL, or publish to Kafka. Emits decision records and audit events as
JSON.

Spec anchors: ASTRA_Implementation_Architecture.md sections 2.9, 3.4, 3.6,
3.7, 4.5, 4.7; PHASE1_SPECIFICATION.md sections 2.2, 4.2, Appendix B.1-B.6.
"""

__version__ = "0.1.0"

from triage.config import ConfigValidationError, TriageConfig, load_config
from triage.engine import TriageDecision, decide, decide_from_paths
from triage.models import (
    CandidateRecord,
    CrossmatchResultInput,
    EvidenceState,
    IdentityTier,
    RecordLoadError,
    load_candidate,
    load_crossmatch,
)
from triage.policy import PolicyDecision, check_eligibility, decide_policy
from triage.priority import PriorityBreakdown, compute_priority, weighted_sum
from triage.queue_tier import assign_queue_tier
from triage.state_machine import CandidateState, InvalidTransitionError, validate_transition

__all__ = [
    "CandidateRecord",
    "CandidateState",
    "ConfigValidationError",
    "CrossmatchResultInput",
    "EvidenceState",
    "IdentityTier",
    "InvalidTransitionError",
    "PolicyDecision",
    "PriorityBreakdown",
    "RecordLoadError",
    "TriageConfig",
    "TriageDecision",
    "assign_queue_tier",
    "check_eligibility",
    "decide",
    "decide_from_paths",
    "decide_policy",
    "compute_priority",
    "load_candidate",
    "load_config",
    "load_crossmatch",
    "validate_transition",
    "weighted_sum",
]