"""Auto-close / routing policy (Phase 2 R2).

Given a candidate record and a cross-match result, determine the eligible
next state. Decision order, with spec provenance (parent =
ASTRA_Implementation_Architecture.md, spec = PHASE1_SPECIFICATION.md):

1. crossmatch evidence_state == EVIDENCE_STALE -> EVIDENCE_STALE. Terminal
   for automation (Appendix B.1; parent 3.7: a stale candidate can never
   satisfy unidentified eligibility, known auto-close or an autonomous gate
   transition). Never escalated, under any gate state.
2. B.1 stale caps reached (3 attempts / 24 h, from config stale_caps)
   -> EVIDENCE_STALE.
3. evidence_state != COMPLETE -> INCOMPLETE_EVIDENCE (parent 2.2 flow,
   3.7 condition 2: QUERY_FAILED / NOT_QUERIED / non-terminal block
   eligibility).
4. required_queries_terminal == false -> INCOMPLETE_EVIDENCE (3.7 cond. 2).
5. solar_system_screen == SCREENING_UNAVAILABLE -> INCOMPLETE_EVIDENCE
   (parent 3.7 line 30: an unavailable Solar-system screen produces
   INCOMPLETE_EVIDENCE, never increased novelty confidence).
6. scores.real_probability < penalties.artifact_threshold -> ARTIFACT_CLOSED
   (2.9). The parent names the artifact penalty but fixes no number; the
   threshold is a config-chosen provisional value (TODO.md).
7. known_object_probability >= auto_close_threshold (0.995) ->
   known_but_anomalous ? PENDING_REVIEW (the separate 3.6 route for
   unusual known objects) : AUTO_CLOSED_KNOWN.
8. coverage_utility < eligibility.coverage_utility_min (0.80) ->
   INCOMPLETE_EVIDENCE (3.7 condition 3).
9. all eligibility conditions pass (1, 4, 5) ->
   gate ON ? PENDING_REVIEW : AUTO_CONFIRMED_UNIDENTIFIED (Appendix B.2).
10. otherwise (complete evidence, ineligible) -> PENDING_REVIEW. Gate state
    only governs confirmation; it never grants or denies review-queue
    access.

Reason codes (stable strings for audit):
EVIDENCE_STALE_TERMINAL, STALE_ATTEMPTS_REACHED:..., STALE_AGE_REACHED:...,
STALE_CAPS_REACHED:..., EVIDENCE_INCOMPLETE, REQUIRED_QUERIES_NOT_TERMINAL,
SSO_SCREEN_UNAVAILABLE, ARTIFACT_BELOW_THRESHOLD, KNOWN_AUTO_CLOSED,
KNOWN_BUT_ANOMALOUS, COVERAGE_BELOW_FLOOR, ELIGIBLE_GATE_ON,
ELIGIBLE_GATE_OFF, INELIGIBLE_COMPLETE_EVIDENCE.
"""

from __future__ import annotations

from dataclasses import dataclass

from triage.config import TriageConfig
from triage.gate import GateContext
from triage.models import CandidateRecord, CrossmatchResultInput, EvidenceState, IdentityTier
from triage.stale import StaleEvaluation
from triage.state_machine import CandidateState


@dataclass(frozen=True)
class PolicyDecision:
    """Outcome of the routing policy for one candidate assertion."""

    next_state: CandidateState
    reason: str
    #: Result of the 3.7 unidentified-eligibility conditions (1, 4, 5).
    #: False for decisions taken before eligibility is reached (steps 1-8).
    eligible: bool
    #: Failed condition codes (empty when eligible or when eligibility was
    #: not evaluated).
    ineligibility_reasons: tuple[str, ...]
    #: The stale evaluation that fed this decision (always present).
    stale: StaleEvaluation | None


def check_eligibility(
    candidate: CandidateRecord,
    crossmatch: CrossmatchResultInput,
    config: TriageConfig,
) -> tuple[bool, tuple[str, ...]]:
    """Evaluate parent 3.7 automated eligibility conditions 1, 4 and 5.

    Condition 2 (terminal required queries) and condition 3 (coverage) are
    enforced earlier in :func:`decide_policy` as evidence gates, and
    condition 6 (the human gate) is enforced by the gate module, so they are
    not re-checked here. Condition 5's SCREENING_UNAVAILABLE case is likewise
    handled as an evidence gate; a POSSIBLE_MOVING_OBJECT here is an
    eligibility failure (it routes to the secondary SSO workflow, not to
    unidentified confirmation).
    """
    el = config.eligibility
    reasons: list[str] = []

    # Condition 1: no identity match reaching Probable; global P(K|D) < 0.10.
    if crossmatch.maximum_identity_tier != IdentityTier.NO_MATCH.value:
        reasons.append("CONDITION_1_IDENTITY_MATCH_AT_OR_ABOVE_PROBABLE")
    if crossmatch.known_object_probability >= el.known_posterior_max:
        reasons.append("CONDITION_1_KNOWN_POSTERIOR_NOT_BELOW_MAX")

    # Condition 4: P(real) >= 0.95, no unmitigated artifact flag, two
    # independent exposures each S/N >= 5, combined S/N >= 10.
    if candidate.scores.real_probability < el.real_probability_min:
        reasons.append("CONDITION_4_REAL_PROBABILITY_BELOW_MIN")
    if candidate.detection_summary.quality_flags:
        reasons.append("CONDITION_4_UNMITIGATED_QUALITY_FLAG")
    ds = candidate.detection_summary
    if ds.independent_exposures < el.min_independent_exposures:
        reasons.append("CONDITION_4_INSUFFICIENT_INDEPENDENT_EXPOSURES")
    if any(s < el.min_snr_per_exposure for s in ds.snr_by_exposure):
        reasons.append("CONDITION_4_SNR_BELOW_MIN_PER_EXPOSURE")
    if ds.combined_snr < el.min_combined_snr:
        reasons.append("CONDITION_4_COMBINED_SNR_BELOW_MIN")

    # Condition 5: Solar-system screen clear (POSSIBLE_MOVING_OBJECT routes
    # to the secondary SSO workflow, not to unidentified confirmation).
    if crossmatch.solar_system_screen != "SCREENED_CLEAR":
        reasons.append("CONDITION_5_SSO_NOT_SCREENED_CLEAR")

    return (not reasons), tuple(reasons)


def decide_policy(
    candidate: CandidateRecord,
    crossmatch: CrossmatchResultInput,
    config: TriageConfig,
    *,
    gate: GateContext,
    stale_eval: StaleEvaluation,
) -> PolicyDecision:
    """Apply the routing policy in the documented order (steps 1-10)."""

    def _decision(state: CandidateState, reason: str, eligible: bool = False,
                  reasons: tuple[str, ...] = ()) -> PolicyDecision:
        return PolicyDecision(
            next_state=state,
            reason=reason,
            eligible=eligible,
            ineligibility_reasons=reasons,
            stale=stale_eval,
        )

    evidence_state = EvidenceState(crossmatch.evidence_state)

    # Step 1: already-terminal stale evidence.
    if evidence_state is EvidenceState.EVIDENCE_STALE:
        return _decision(CandidateState.EVIDENCE_STALE, "EVIDENCE_STALE_TERMINAL")

    # Step 2: B.1 caps reached while the evidence state is cap-applicable.
    if stale_eval.is_stale:
        return _decision(
            CandidateState.EVIDENCE_STALE,
            stale_eval.reason or "STALE_CAPS_REACHED",
        )

    # Step 3: evidence not complete (within caps).
    if evidence_state is not EvidenceState.COMPLETE:
        return _decision(CandidateState.INCOMPLETE_EVIDENCE, "EVIDENCE_INCOMPLETE")

    # Step 4: required queries not terminal.
    if not crossmatch.required_queries_terminal:
        return _decision(
            CandidateState.INCOMPLETE_EVIDENCE, "REQUIRED_QUERIES_NOT_TERMINAL"
        )

    # Step 5: Solar-system screen unavailable.
    if crossmatch.solar_system_screen == "SCREENING_UNAVAILABLE":
        return _decision(
            CandidateState.INCOMPLETE_EVIDENCE, "SSO_SCREEN_UNAVAILABLE"
        )

    # Step 6: artifact closure (threshold from config; parent fixes none).
    if candidate.scores.real_probability < config.penalties.artifact_threshold:
        return _decision(CandidateState.ARTIFACT_CLOSED, "ARTIFACT_BELOW_THRESHOLD")

    # Step 7: known auto-close at 0.995, with the known_but_anomalous route.
    if crossmatch.known_object_probability >= config.auto_close_threshold:
        if candidate.known_but_anomalous:
            return _decision(CandidateState.PENDING_REVIEW, "KNOWN_BUT_ANOMALOUS")
        return _decision(CandidateState.AUTO_CLOSED_KNOWN, "KNOWN_AUTO_CLOSED")

    # Step 8: coverage utility below the 3.7 condition-3 floor.
    if crossmatch.coverage_utility < config.eligibility.coverage_utility_min:
        return _decision(
            CandidateState.INCOMPLETE_EVIDENCE, "COVERAGE_BELOW_FLOOR"
        )

    # Steps 9-10: eligibility, then the gate.
    eligible, reasons = check_eligibility(candidate, crossmatch, config)
    if eligible:
        if gate.state == "ON":
            return _decision(
                CandidateState.PENDING_REVIEW, "ELIGIBLE_GATE_ON",
                eligible=True,
            )
        return _decision(
            CandidateState.AUTO_CONFIRMED_UNIDENTIFIED, "ELIGIBLE_GATE_OFF",
            eligible=True,
        )
    # Step 10: complete evidence, but not eligible for automated
    # confirmation. Gate ON: queue for human review (the review queue exists
    # independently of the autonomous gate). Gate OFF (Appendix B.2): the
    # pipeline runs autonomous-only; a candidate that cannot be
    # auto-confirmed returns to evidence collection instead of waiting in a
    # queue the autonomous policy has not authorized. This routing is an
    # AC1-driven interpretation of the gate-OFF case (the parent 2.2 flow
    # only sketches the gate-ON path); recorded in README.md and TODO.md.
    if gate.state == "OFF":
        return _decision(
            CandidateState.INCOMPLETE_EVIDENCE, "INELIGIBLE_GATE_OFF",
            eligible=False, reasons=reasons,
        )
    return _decision(
        CandidateState.PENDING_REVIEW, "INELIGIBLE_COMPLETE_EVIDENCE",
        eligible=False, reasons=reasons,
    )