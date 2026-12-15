"""Triage engine: one candidate assertion + one cross-match result -> one
decision record (Phase 2 R9-R11).

Pipeline: loaders -> config -> gate context -> stale-caps evaluation ->
routing policy -> priority -> queue tier -> exploration flag -> audit event
(canonical JSON + SHA-256, Appendix B.3). Every emitted transition is
validated against the Phase 1 state machine before the record is returned.

Output only: no PostgreSQL writes, no Kafka publishing, no catalog queries
(SCOPE). The decision record and its audit event are plain JSON.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from triage.audit import AUDIT_EVENT_FIELDS, build_audit_event, hash_audit_event
from triage.config import TriageConfig, load_config
from triage.exploration import candidate_exploration_flag
from triage.gate import GateError, build_gate_context, gate_actor
from triage.models import (
    CandidateRecord,
    CrossmatchResultInput,
    load_candidate,
    load_crossmatch,
)
from triage.policy import PolicyDecision, decide_policy
from triage.priority import PriorityBreakdown, compute_priority
from triage.queue_tier import assign_queue_tier
from triage.stale import evaluate_stale
from triage.state_machine import CandidateState, validate_transition

#: Candidates enter triage mid-enrichment (parent 2.2 flow), so the previous
#: state of every triage decision is ENRICHING.
PREVIOUS_STATE = CandidateState.ENRICHING


@dataclass(frozen=True)
class TriageDecision:
    """The JSON decision record emitted for one candidate assertion."""

    candidate_id: str
    assertion_version: int
    evidence_hash: str
    previous_state: str
    next_state: str
    transition_reason: str
    priority: float
    queue_tier: str
    exploration_flag: bool
    gate_state: str
    policy_version: str
    config_hash: str
    weights: dict[str, float]
    eligibility: dict[str, Any]
    external_reporting_permitted: bool
    actor: list[str] | None
    timestamp: str
    seed: int
    audit_event: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe representation (the CLI prints exactly this)."""
        return {
            "candidate_id": self.candidate_id,
            "assertion_version": self.assertion_version,
            "evidence_hash": self.evidence_hash,
            "previous_state": self.previous_state,
            "next_state": self.next_state,
            "transition_reason": self.transition_reason,
            "priority": self.priority,
            "queue_tier": self.queue_tier,
            "exploration_flag": self.exploration_flag,
            "gate_state": self.gate_state,
            "policy_version": self.policy_version,
            "config_hash": self.config_hash,
            "weights": dict(self.weights),
            "eligibility": dict(self.eligibility),
            "external_reporting_permitted": self.external_reporting_permitted,
            "actor": list(self.actor) if self.actor is not None else None,
            "timestamp": self.timestamp,
            "seed": self.seed,
            "audit_event": dict(self.audit_event),
        }


def decide(
    candidate: CandidateRecord,
    crossmatch: CrossmatchResultInput,
    config: TriageConfig,
    *,
    now: datetime | None = None,
) -> TriageDecision:
    """Run the full triage pipeline and return the decision record.

    ``now`` fixes the timestamp and the stale-age clock (deterministic runs
    in tests and replays). Defaults to the current UTC time.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    now = now.astimezone(timezone.utc)
    timestamp = now.isoformat().replace("+00:00", "Z")

    # B.2: a malformed gate-OFF config fails loudly here, never silently.
    gate = build_gate_context(config)

    stale_eval = evaluate_stale(
        evidence_state=crossmatch.evidence_state,
        evidence_retry_count=candidate.evidence_retry_count,
        evidence_last_attempt_at=candidate.evidence_last_attempt_at,
        now=now,
        caps=config.stale_caps,
    )

    decision: PolicyDecision = decide_policy(
        candidate, crossmatch, config, gate=gate, stale_eval=stale_eval
    )

    # The state machine validates every emitted transition (2.9 / Phase 1 set).
    validate_transition(PREVIOUS_STATE, decision.next_state)

    breakdown: PriorityBreakdown = compute_priority(
        candidate, crossmatch, stale_eval=stale_eval, config=config
    )
    tier = assign_queue_tier(breakdown.priority, config.queue_boundaries)

    # R7 exploration: review-capacity sample for review-queue decisions,
    # audit sample for auto-rejects; all other decisions are unflagged.
    if decision.next_state is CandidateState.PENDING_REVIEW:
        exploration_flag = candidate_exploration_flag(
            candidate_id=candidate.candidate_id,
            seed=config.exploration.seed,
            rate=config.exploration.review_rate,
        )
    elif decision.next_state is CandidateState.AUTO_CLOSED_KNOWN:
        exploration_flag = candidate_exploration_flag(
            candidate_id=candidate.candidate_id,
            seed=config.exploration.seed,
            rate=config.exploration.auto_reject_rate,
        )
    else:
        exploration_flag = False

    actor = gate_actor(gate)
    event = build_audit_event(
        candidate_id=candidate.candidate_id,
        assertion_version=candidate.assertion_version,
        evidence_hash=candidate.evidence_hash,
        policy_version=config.policy_version,
        config_hash=config.config_hash,
        weights=config.weights.as_dict(),
        priority=breakdown.priority,
        queue_tier=tier,
        next_state=decision.next_state.value,
        transition_reason=decision.reason,
        exploration_flag=exploration_flag,
        gate_state=gate.state,
        actor=actor,
        timestamp=timestamp,
        seed=config.exploration.seed,
        external_reporting_permitted=gate.external_reporting_permitted,
    )
    # B.3: the hash covers the 16-field canonical payload; event_hash is
    # stored alongside it (not inside the hashed body).
    event["event_hash"] = hash_audit_event(event)

    return TriageDecision(
        candidate_id=candidate.candidate_id,
        assertion_version=candidate.assertion_version,
        evidence_hash=candidate.evidence_hash,
        previous_state=PREVIOUS_STATE.value,
        next_state=decision.next_state.value,
        transition_reason=decision.reason,
        priority=breakdown.priority,
        queue_tier=tier,
        exploration_flag=exploration_flag,
        gate_state=gate.state,
        policy_version=config.policy_version,
        config_hash=config.config_hash,
        weights=config.weights.as_dict(),
        eligibility={
            "eligible": decision.eligible,
            "reasons": list(decision.ineligibility_reasons),
        },
        external_reporting_permitted=gate.external_reporting_permitted,
        actor=actor,
        timestamp=timestamp,
        seed=config.exploration.seed,
        audit_event=event,
    )


def decide_from_paths(
    config_path: str,
    candidate_path: str,
    crossmatch_path: str,
    *,
    now: datetime | None = None,
) -> TriageDecision:
    """Load config + candidate + crossmatch from disk and decide (CLI path)."""
    config = load_config(config_path)
    candidate = load_candidate(candidate_path)
    crossmatch = load_crossmatch(crossmatch_path)
    return decide(candidate, crossmatch, config, now=now)