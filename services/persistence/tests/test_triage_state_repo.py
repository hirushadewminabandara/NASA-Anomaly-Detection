"""TriageStateRepository: get / upsert, plus the lease compare-and-swap on
lease_version (a stale expected_lease_version raises CASConflictError)."""

from __future__ import annotations

import pytest
from conftest import make_candidate, make_triage_state
from persistence.errors import CASConflictError


def _candidate(repos, candidate_id="cand-1"):
    repos.candidates.create_candidate(make_candidate(candidate_id))


def test_upsert_then_get(repos):
    _candidate(repos)
    repos.triage_state.upsert_triage_state(make_triage_state("cand-1", queue_tier="T1", priority=0.9))
    got = repos.triage_state.get_triage_state("cand-1")
    assert got is not None
    assert got.queue_tier == "T1"
    assert got.priority == pytest.approx(0.9)


def test_get_missing_returns_none(repos):
    assert repos.triage_state.get_triage_state("nope") is None


def test_upsert_updates_existing(repos):
    _candidate(repos)
    repos.triage_state.upsert_triage_state(make_triage_state("cand-1", queue_tier="T2"))
    repos.triage_state.upsert_triage_state(make_triage_state("cand-1", queue_tier="T1"))
    assert repos.triage_state.get_triage_state("cand-1").queue_tier == "T1"


def test_lease_cas_success_increments_lease_version(repos):
    _candidate(repos)
    repos.triage_state.upsert_triage_state(make_triage_state("cand-1", lease_version=0))
    updated = repos.triage_state.upsert_triage_state(
        make_triage_state("cand-1", lease_owner="reviewer-1", lease_version=0),
        expected_lease_version=0,
    )
    assert updated.lease_version == 1
    assert updated.lease_owner == "reviewer-1"
    assert repos.triage_state.get_triage_state("cand-1").lease_version == 1


def test_lease_cas_stale_raises(repos):
    _candidate(repos)
    repos.triage_state.upsert_triage_state(make_triage_state("cand-1", lease_version=0))
    # First acquisition (expected=0) bumps lease_version to 1.
    repos.triage_state.upsert_triage_state(
        make_triage_state("cand-1", lease_owner="reviewer-1", lease_version=0),
        expected_lease_version=0,
    )
    # A second reviewer still expecting lease_version=0 loses the CAS.
    with pytest.raises(CASConflictError):
        repos.triage_state.upsert_triage_state(
            make_triage_state("cand-1", lease_owner="reviewer-2", lease_version=0),
            expected_lease_version=0,
        )


def test_explanation_codes_roundtrip(repos):
    _candidate(repos)
    repos.triage_state.upsert_triage_state(
        make_triage_state("cand-1", explanation_codes=["high_anomaly", "no_catalog_match"])
    )
    got = repos.triage_state.get_triage_state("cand-1")
    assert got.explanation_codes == ["high_anomaly", "no_catalog_match"]