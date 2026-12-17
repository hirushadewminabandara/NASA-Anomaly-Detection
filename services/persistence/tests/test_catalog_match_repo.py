"""CatalogMatchRepository: per-catalog crossmatch rows for an assertion."""

from __future__ import annotations

import pytest
from conftest import make_assertion, make_candidate, make_catalog_match
from persistence.errors import UniqueViolation


def _assertion_id(repos, candidate_id="cand-1"):
    repos.candidates.create_candidate(make_candidate(candidate_id))
    repos.assertions.append_assertion(make_assertion(candidate_id, version=1))
    return f"assert-{candidate_id}-v1"


def test_insert_and_get(repos):
    aid = _assertion_id(repos)
    matches = [
        make_catalog_match(aid, match_id="m1", catalog_name="gaia_dr4"),
        make_catalog_match(aid, match_id="m2", catalog_name="simbad"),
    ]
    inserted = repos.catalog_matches.insert_matches(aid, matches)
    assert len(inserted) == 2
    got = repos.catalog_matches.get_matches_by_assertion(aid)
    assert {m.match_id for m in got} == {"m1", "m2"}


def test_insert_stamps_assertion_id(repos):
    aid = _assertion_id(repos)
    # A match built with a placeholder assertion_id is stamped with the real one.
    inserted = repos.catalog_matches.insert_matches(aid, [make_catalog_match("placeholder", match_id="m1")])
    assert inserted[0].assertion_id == aid
    assert len(repos.catalog_matches.get_matches_by_assertion(aid)) == 1


def test_get_empty(repos):
    aid = _assertion_id(repos)
    assert repos.catalog_matches.get_matches_by_assertion(aid) == []


def test_duplicate_match_id_raises(repos):
    aid = _assertion_id(repos)
    repos.catalog_matches.insert_matches(aid, [make_catalog_match(aid, match_id="m1")])
    with pytest.raises(UniqueViolation):
        repos.catalog_matches.insert_matches(aid, [make_catalog_match(aid, match_id="m1")])


def test_json_fields_roundtrip(repos):
    aid = _assertion_id(repos)
    m = make_catalog_match(
        aid, match_id="m1",
        propagated_position={"ra": 1.0, "dec": 2.0},
        details={"rows_returned": 3},
    )
    repos.catalog_matches.insert_matches(aid, [m])
    got = repos.catalog_matches.get_matches_by_assertion(aid)[0]
    assert got.propagated_position == {"ra": 1.0, "dec": 2.0}
    assert got.details == {"rows_returned": 3}