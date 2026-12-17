"""R4/R5: update_candidate_with_cas compare-and-swap semantics on BOTH
backends - success increments the version; a stale expected version raises
CASConflictError carrying the authoritative current_version + current_state;
the race case (two sequential CAS on the same expected version) fails the
second."""

from __future__ import annotations

import pytest
from conftest import make_candidate
from persistence.errors import CASConflictError


def test_cas_success_increments_version(repos):
    repos.candidates.create_candidate(make_candidate("cand-1", current_version=1))
    updated = repos.candidates.update_candidate_with_cas(
        "cand-1", expected_entity_version=1, updates={"state": "IN_REVIEW"}
    )
    assert updated.current_version == 2
    assert updated.state == "IN_REVIEW"
    got = repos.candidates.get_candidate("cand-1")
    assert got.current_version == 2
    assert got.state == "IN_REVIEW"


def test_cas_stale_raises_with_current_version_and_state(repos):
    repos.candidates.create_candidate(make_candidate("cand-1", current_version=5, state="IN_REVIEW"))
    with pytest.raises(CASConflictError) as ei:
        repos.candidates.update_candidate_with_cas(
            "cand-1", expected_entity_version=3, updates={"state": "X"}
        )
    assert ei.value.current_version == 5
    assert ei.value.current_state == "IN_REVIEW"


def test_cas_race_two_calls_same_expected_version(repos):
    # R4 race: two sequential CAS with the same expected_version -> second fails.
    repos.candidates.create_candidate(make_candidate("cand-1", current_version=1))
    first = repos.candidates.update_candidate_with_cas("cand-1", 1, {"state": "A"})
    assert first.current_version == 2
    with pytest.raises(CASConflictError) as ei:
        repos.candidates.update_candidate_with_cas("cand-1", 1, {"state": "B"})  # stale expected=1
    assert ei.value.current_version == 2


def test_cas_updates_numeric_field(repos):
    repos.candidates.create_candidate(make_candidate("cand-1", current_version=1, priority=0.5))
    updated = repos.candidates.update_candidate_with_cas("cand-1", 1, {"priority": 0.9})
    assert updated.priority == pytest.approx(0.9)
    assert updated.current_version == 2


def test_cas_rejects_invented_column(repos):
    # R11: no invented columns - the updatable set is whitelisted.
    repos.candidates.create_candidate(make_candidate("cand-1"))
    with pytest.raises(ValueError):
        repos.candidates.update_candidate_with_cas("cand-1", 1, {"not_a_column": 1})