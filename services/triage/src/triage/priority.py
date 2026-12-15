"""Weighted priority formula (parent section 3.6, Phase 2 R3).

    priority = clip(w_A*A + w_C*C + w_R*R + w_U*U + w_F*F + w_E*E - penalties, 0, 1)

- A: calibrated anomaly score (candidate scores.anomaly_score).
- C/R/U/F/E: scientific class utility, rarity/novel-context, time urgency,
  follow-up feasibility, evidence quality. Parent 3.6 names these inputs but
  parent 4.5 carries no fields for them, so they are an explicit
  caller-supplied PriorityInputs block (recorded in TODO.md).
- Weights come from config (provisional per Appendix B.6; must sum to 1.0
  within 1e-9, enforced at load time).
- Priority is a ranking value, NOT a discovery probability (3.6).

Penalties (3.6 names them; magnitudes are config-chosen provisional values,
TODO.md), applied in this fixed order for determinism:

1. low_real_probability:  scores.real_probability < real_probability_floor
2. incomplete_coverage:   coverage_utility < coverage_utility_floor
3. stale_evidence:        the B.1 stale evaluation fired
4. crowded_field:         candidate.crowded_field_ambiguity is true
5. sso_screen_unavailable: solar_system_screen == SCREENING_UNAVAILABLE
"""

from __future__ import annotations

from dataclasses import dataclass

from triage.config import TriageConfig, Weights
from triage.models import CandidateRecord, CrossmatchResultInput, PriorityInputs
from triage.stale import StaleEvaluation


@dataclass(frozen=True)
class PriorityBreakdown:
    """The clipped priority plus the full penalty audit trail."""

    priority: float
    #: Weighted sum BEFORE penalties (unclipped).
    weighted_sum: float
    #: (code, amount) pairs in application order; empty when clean.
    penalties_applied: tuple[tuple[str, float], ...]


def _clip(value: float) -> float:
    return max(0.0, min(1.0, value))


def weighted_sum(
    *,
    anomaly_score: float,
    priority_inputs: PriorityInputs,
    weights: Weights,
) -> float:
    """The 3.6 weighted sum (unclipped, no penalties). Pure formula for tests."""
    return (
        weights.anomaly * anomaly_score
        + weights.class_utility * priority_inputs.class_utility
        + weights.rarity * priority_inputs.rarity
        + weights.urgency * priority_inputs.urgency
        + weights.feasibility * priority_inputs.feasibility
        + weights.evidence_quality * priority_inputs.evidence_quality
    )


def compute_priority(
    candidate: CandidateRecord,
    crossmatch: CrossmatchResultInput,
    *,
    stale_eval: StaleEvaluation | None,
    config: TriageConfig,
) -> PriorityBreakdown:
    """Compute the clipped priority with the config penalties applied."""
    pen = config.penalties
    ws = weighted_sum(
        anomaly_score=candidate.scores.anomaly_score,
        priority_inputs=candidate.priority_inputs,
        weights=config.weights,
    )

    penalties: list[tuple[str, float]] = []
    if candidate.scores.real_probability < pen.real_probability_floor:
        penalties.append(("low_real_probability", pen.low_real_probability))
    if crossmatch.coverage_utility < pen.coverage_utility_floor:
        penalties.append(("incomplete_coverage", pen.incomplete_coverage))
    if stale_eval is not None and stale_eval.is_stale:
        penalties.append(("stale_evidence", pen.stale_evidence))
    if candidate.crowded_field_ambiguity:
        penalties.append(("crowded_field", pen.crowded_field))
    if crossmatch.solar_system_screen == "SCREENING_UNAVAILABLE":
        penalties.append(("sso_screen_unavailable", pen.sso_screen_unavailable))

    total_penalty = sum(amount for _, amount in penalties)
    return PriorityBreakdown(
        priority=_clip(ws - total_penalty),
        weighted_sum=ws,
        penalties_applied=tuple(penalties),
    )