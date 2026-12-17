"""CandidateRepository create / get / list / unique-designation, on BOTH
backends (the parameterized ``repos`` fixture)."""

from __future__ import annotations

import pytest
from conftest import make_candidate
from persistence.errors import UniqueViolation


def test_create_then_get(repos):
    repos.candidates.create_candidate(make_candidate("cand-1"))
    got = repos.candidates.get_candidate("cand-1")
    assert got is not None
    assert got.candidate_id == "cand-1"
    assert got.state == "INGESTED"
    assert got.evidence_complete is True


def test_get_missing_returns_none(repos):
    assert repos.candidates.get_candidate("nope") is None


def test_duplicate_internal_designation_raises(repos):
    repos.candidates.create_candidate(make_candidate("cand-1", internal_designation="ASTRA-DUP"))
    with pytest.raises(UniqueViolation):
        repos.candidates.create_candidate(make_candidate("cand-2", internal_designation="ASTRA-DUP"))


def test_duplicate_candidate_id_raises(repos):
    repos.candidates.create_candidate(make_candidate("cand-1"))
    with pytest.raises(UniqueViolation):
        repos.candidates.create_candidate(make_candidate("cand-1"))


def test_list_and_cursor_pagination(repos):
    for i in range(3):
        repos.candidates.create_candidate(make_candidate(f"cand-{i}"))
    assert len(repos.candidates.list_candidates(limit=10)) == 3
    page = repos.candidates.list_candidates(limit=2)
    assert len(page) == 2
    rest = repos.candidates.list_candidates(limit=10, after=page[-1].candidate_id)
    assert all(c.candidate_id > page[-1].candidate_id for c in rest)


def test_sample_candidate_fixture_roundtrips(repos, sample_candidate_model):
    repos.candidates.create_candidate(sample_candidate_model)
    got = repos.candidates.get_candidate(sample_candidate_model.candidate_id)
    assert got is not None
    assert got.internal_designation == sample_candidate_model.internal_designation
    assert got.anomaly_score == pytest.approx(sample_candidate_model.anomaly_score)
    assert got.evidence_complete is True
    # evidence_hash stored verbatim, never recomputed (R14)
    assert got.current_evidence_hash == sample_candidate_model.current_evidence_hash