"""AC1 state-machine tests (task R5): legal edges, terminality, invalid raises."""
from __future__ import annotations

import pytest

from triage.state_machine import (
    CandidateState,
    InvalidTransitionError,
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    is_legal_transition,
    is_terminal,
    validate_transition,
)

ALL_STATES = list(CandidateState)


def test_ingested_to_enriching():
    validate_transition(CandidateState.INGESTED, CandidateState.ENRICHING)


def test_enriching_all_six_targets():
    """R5: ENRICHING fans out to the six Phase 1 decision states."""
    for target in (
        "ARTIFACT_CLOSED",
        "AUTO_CLOSED_KNOWN",
        "AUTO_CONFIRMED_UNIDENTIFIED",
        "EVIDENCE_STALE",
        "INCOMPLETE_EVIDENCE",
        "PENDING_REVIEW",
    ):
        validate_transition(CandidateState.ENRICHING, CandidateState[target])


def test_every_legal_edge_accepted():
    """All declared edges pass validation; no undeclared edge does."""
    for source, targets in LEGAL_TRANSITIONS.items():
        for target in targets:
            validate_transition(source, target)
    declared = {
        (s, t) for s, ts in LEGAL_TRANSITIONS.items() for t in ts
    }
    for source in ALL_STATES:
        for target in ALL_STATES:
            assert is_legal_transition(source, target) == ((source, target) in declared)


def test_incomplete_evidence_paths():
    validate_transition(CandidateState.INCOMPLETE_EVIDENCE, CandidateState.ENRICHING)
    validate_transition(CandidateState.INCOMPLETE_EVIDENCE, CandidateState.EVIDENCE_STALE)


def test_evidence_stale_terminal():
    """AC1: EVIDENCE_STALE is terminal for automation; -> PENDING_REVIEW rejected."""
    assert is_terminal(CandidateState.EVIDENCE_STALE)
    for target in ALL_STATES:
        assert not is_legal_transition(CandidateState.EVIDENCE_STALE, target)
        with pytest.raises(InvalidTransitionError):
            validate_transition(CandidateState.EVIDENCE_STALE, target)


def test_auto_closed_known_cannot_reach_confirmed():
    """AC1: AUTO_CLOSED_KNOWN cannot go to CONFIRMED_UNIDENTIFIED."""
    assert not is_legal_transition(
        CandidateState.AUTO_CLOSED_KNOWN, CandidateState.AUTO_CONFIRMED_UNIDENTIFIED
    )
    with pytest.raises(InvalidTransitionError):
        validate_transition(
            CandidateState.AUTO_CLOSED_KNOWN, CandidateState.AUTO_CONFIRMED_UNIDENTIFIED
        )


def test_all_terminal_states_have_no_outgoing():
    assert {s.name for s in TERMINAL_STATES} == {
        "ARTIFACT_CLOSED", "AUTO_CLOSED_KNOWN", "AUTO_CONFIRMED_UNIDENTIFIED",
        "EVIDENCE_STALE", "PENDING_REVIEW",
    }
    for state in TERMINAL_STATES:
        for target in ALL_STATES:
            assert not is_legal_transition(state, target)


def test_invalid_from_ingested():
    for target in ("PENDING_REVIEW", "EVIDENCE_STALE", "AUTO_CLOSED_KNOWN"):
        with pytest.raises(InvalidTransitionError):
            validate_transition(CandidateState.INGESTED, CandidateState[target])


def test_unknown_states_raise_value_error():
    with pytest.raises(ValueError):
        validate_transition("NOT_A_STATE", "ENRICHING")
    with pytest.raises(ValueError):
        validate_transition("ENRICHING", "NOT_A_STATE")


def test_string_arguments_accepted():
    validate_transition("ENRICHING", "PENDING_REVIEW")  # must not raise
    assert is_legal_transition("ENRICHING", "PENDING_REVIEW")


def test_self_transition_rejected():
    assert not is_legal_transition(CandidateState.ENRICHING, CandidateState.ENRICHING)
    with pytest.raises(InvalidTransitionError):
        validate_transition(CandidateState.ENRICHING, CandidateState.ENRICHING)


def test_is_terminal_helper():
    assert is_terminal(CandidateState.EVIDENCE_STALE)
    assert is_terminal(CandidateState.PENDING_REVIEW)
    assert not is_terminal(CandidateState.ENRICHING)
    assert not is_terminal(CandidateState.INGESTED)