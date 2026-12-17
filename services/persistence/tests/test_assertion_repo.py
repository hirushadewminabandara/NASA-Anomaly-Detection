"""CandidateAssertionRepository: immutable versioned assertions; appending is
the version bump on the candidate. UNIQUE(candidate_id, version) and
UNIQUE(candidate_id, evidence_hash) enforced on both backends."""

from __future__ import annotations

import pytest
from conftest import make_assertion, make_candidate
from persistence.errors import UniqueViolation


def _candidate(repos, candidate_id="cand-1", **ov):
    repos.candidates.create_candidate(make_candidate(candidate_id, **ov))


def test_append_sets_candidate_version_and_hash(repos):
    _candidate(repos, current_version=1, current_evidence_hash="initial")
    repos.assertions.append_assertion(make_assertion("cand-1", version=1, evidence_hash="h1"))
    cand = repos.candidates.get_candidate("cand-1")
    assert cand.current_version == 1
    assert cand.current_evidence_hash == "h1"


def test_second_assertion_bumps_again(repos):
    _candidate(repos, current_version=1)
    repos.assertions.append_assertion(make_assertion("cand-1", version=1, evidence_hash="h1"))
    repos.assertions.append_assertion(make_assertion("cand-1", version=2, evidence_hash="h2"))
    cand = repos.candidates.get_candidate("cand-1")
    assert cand.current_version == 2
    assert cand.current_evidence_hash == "h2"


def test_get_assertions_ordered_by_version(repos):
    _candidate(repos)
    repos.assertions.append_assertion(make_assertion("cand-1", version=2, evidence_hash="h2"))
    repos.assertions.append_assertion(make_assertion("cand-1", version=1, evidence_hash="h1"))
    got = repos.assertions.get_assertions_by_candidate("cand-1")
    assert [a.version for a in got] == [1, 2]


def test_duplicate_version_raises(repos):
    _candidate(repos)
    repos.assertions.append_assertion(make_assertion("cand-1", version=1, evidence_hash="h1"))
    with pytest.raises(UniqueViolation):
        repos.assertions.append_assertion(
            make_assertion("cand-1", version=1, evidence_hash="h2", assertion_id="assert-dup-version")
        )


def test_duplicate_evidence_hash_raises(repos):
    _candidate(repos)
    repos.assertions.append_assertion(make_assertion("cand-1", version=1, evidence_hash="h1"))
    with pytest.raises(UniqueViolation):
        repos.assertions.append_assertion(make_assertion("cand-1", version=2, evidence_hash="h1"))


def test_json_fields_roundtrip(repos):
    _candidate(repos)
    a = make_assertion("cand-1", version=1)
    repos.assertions.append_assertion(a)
    got = repos.assertions.get_assertions_by_candidate("cand-1")[0]
    assert got.detection_summary == a.detection_summary
    assert got.scores == a.scores
    assert got.provisional_class == a.provisional_class
    assert got.provenance == a.provenance
    assert got.replay_manifest_uri == a.replay_manifest_uri