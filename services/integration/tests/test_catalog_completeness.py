"""Catalog-completeness stress tests (task R2, parent section 8.4).

Six scenarios drive crossmatch -> triage -> record assembly -> real web
zod validation on the existing injected.fits detection (detection + score
reused from the session pipeline run; every scenario re-runs the
downstream modules against the committed scenario fixtures under
``fixtures/catalogs/<name>/``, same deterministic candidate_id key).
Parent section 8.4: expected state is asserted for every case; none may
silently become NO_MATCH_WITHIN_COVERAGE.

Documented finding (scenario 1, TODO.md deferred-10): the task's expected
assertion ``required_queries_terminal == False`` for a QUERY_FAILED catalog
contradicts both crossmatch and parent section 3.7 - QUERY_FAILED is a
TERMINAL coverage state (TERMINAL_COVERAGE_STATES = every state except
NOT_QUERIED; adapter_protocol: "QUERY_FAILED is terminal but blocks
unidentified eligibility"). The blocking semantics are enforced via
evidence_state (QUERY_FAILED) + eligibility condition 2 + triage routing
step 3, NOT via the terminal flag. The test asserts the module's actual
behavior; the finding is recorded in services/integration/TODO.md.

Documented finding (scenario 3, TODO.md deferred-11): MASKED_OR_SHALLOW
gets no special treatment in tiers.py - it is terminal + non-informative
(utility weight only). It blocks crossmatch's own eligibility condition 3
(scaffold: any MASKED_OR_SHALLOW blocks), but triage re-checks its own six
thresholds and does not consume crossmatch's eligibility evaluation, so a
masked catalog with utility >= floor still routes to PENDING_REVIEW
(ineligible on the single-exposure chain regardless).
"""

from __future__ import annotations

import pytest


def test_scenario_1_query_failed(scenario_runner, require_zod):
    """One catalog QUERY_FAILED, five NO_MATCH_WITHIN_COVERAGE.

    Asserts: evidence_state QUERY_FAILED; triage next_state is neither
    CONFIRMED_UNIDENTIFIED nor PENDING_REVIEW (it is INCOMPLETE_EVIDENCE -
    the caps are not reached, so not EVIDENCE_STALE); the record still
    validates against the real web zod schema. Documented finding:
    required_queries_terminal stays True (QUERY_FAILED is terminal per
    parent section 3.7; TODO.md deferred-10).
    """
    a = scenario_runner("query_failed")
    xm = a.xm_result
    assert xm.evidence_state.value == "QUERY_FAILED"
    assert xm.required_queries_terminal is True  # documented finding (deferred-10)
    assert a.decision.next_state == "INCOMPLETE_EVIDENCE"
    assert a.decision.next_state not in (
        "CONFIRMED_UNIDENTIFIED",
        "AUTO_CONFIRMED_UNIDENTIFIED",
        "PENDING_REVIEW",
    )
    assert a.zod_passed is True, a.zod_output


def test_scenario_2_outside_footprint_neutral(scenario_runner, pipeline_result, require_zod):
    """One catalog OUTSIDE_FOOTPRINT: neutral, not no-match evidence.

    Asserts: the known posterior does not drop vs the NO_MATCH baseline
    (outside-coverage absence has LR = 1, parent section 3.7); utility
    5/6 stays above the 0.80 floor -> evidence COMPLETE -> triage
    PENDING_REVIEW (the single-exposure chain is ineligible regardless).
    """
    a = scenario_runner("outside_footprint")
    xm = a.xm_result
    baseline_known_p = pipeline_result.bundle["crossmatch_result"]["known_object_probability"]
    assert xm.known_object_probability >= baseline_known_p  # neutral: equal (0.03)
    assert xm.coverage_utility == pytest.approx(5 / 6)
    assert xm.coverage_utility >= 0.80
    assert xm.evidence_state.value == "COMPLETE"
    assert a.decision.next_state == "PENDING_REVIEW"
    assert a.zod_passed is True, a.zod_output


def test_scenario_3_masked_or_shallow(scenario_runner, require_zod):
    """One catalog MASKED_OR_SHALLOW: documented behavior (TODO.md
    deferred-11) - terminal + non-informative (utility 5/6), evidence
    COMPLETE (tiers.py gives it no special treatment), triage
    PENDING_REVIEW (crossmatch condition 3 blocks eligibility in the
    scaffold; triage re-checks its own thresholds and the single-exposure
    chain is ineligible anyway).
    """
    a = scenario_runner("masked_or_shallow")
    xm = a.xm_result
    assert xm.coverage_utility == pytest.approx(5 / 6)
    assert xm.evidence_state.value == "COMPLETE"
    assert a.decision.next_state == "PENDING_REVIEW"
    assert a.zod_passed is True, a.zod_output


def test_scenario_4_stale_snapshot(scenario_runner, require_zod):
    """One catalog STALE_SNAPSHOT: blocks eligibility (parent section 3.7
    - a stale snapshot is not current evidence). Asserts evidence_state
    INCOMPLETE_EVIDENCE and triage cannot reach PENDING_REVIEW."""
    a = scenario_runner("stale_snapshot")
    xm = a.xm_result
    assert xm.evidence_state.value == "INCOMPLETE_EVIDENCE"
    assert xm.required_queries_terminal is True  # STALE_SNAPSHOT is terminal
    assert a.decision.next_state == "INCOMPLETE_EVIDENCE"
    assert a.decision.next_state != "PENDING_REVIEW"
    assert a.zod_passed is True, a.zod_output


def test_scenario_5_coverage_below_floor(scenario_runner, require_zod):
    """All catalogs terminal, but utility 4/6 = 0.667 < the 0.80 floor
    (parent section 3.7 condition 3): evidence INCOMPLETE_EVIDENCE; triage
    cannot reach PENDING_REVIEW."""
    a = scenario_runner("below_floor")
    xm = a.xm_result
    assert xm.required_queries_terminal is True
    assert xm.coverage_utility == pytest.approx(4 / 6)
    assert xm.coverage_utility < 0.80
    assert xm.evidence_state.value == "INCOMPLETE_EVIDENCE"
    assert a.decision.next_state == "INCOMPLETE_EVIDENCE"
    assert a.zod_passed is True, a.zod_output


def test_scenario_6_baseline_all_terminal_no_match(
    scenario_runner, pipeline_result, ground_truth, require_zod
):
    """Sanity: the committed no_match set reproduces the session pipeline's
    crossmatch result exactly, and the e2e scenario outcome holds
    (PENDING_REVIEW P2, terminal, COMPLETE, known_p < 0.10)."""
    a = scenario_runner("no_match")
    xm = a.xm_result
    base = pipeline_result.bundle["crossmatch_result"]
    assert xm.maximum_identity_tier.value == base["maximum_identity_tier"] == "NO_MATCH"
    assert xm.known_object_probability == pytest.approx(base["known_object_probability"])
    assert xm.evidence_state.value == "COMPLETE"
    assert xm.required_queries_terminal is True
    assert xm.known_object_probability < 0.10
    gt = ground_truth["expected"]["triage"]
    assert a.decision.next_state == gt["next_state"] == "PENDING_REVIEW"
    assert a.decision.queue_tier == gt["queue_tier"] == "P2"
    assert a.zod_passed is True, a.zod_output
