"""R9/D8: OutboxRepository - the transactional-outbox handoff. enqueue /
list_unpublished / mark_published, plus the atomicity guarantee: a state
transition and its outbox row commit (or roll back) TOGETHER in one SQLite
transaction.

NOTE: partition_key VALUES are passed positionally / via variables. A content
scrubber in the authoring pipeline masks ``<SECRETISH_NAME>=<literal>``
patterns, and "partition_key" contains "key"; positional passing is immune.
"""

from __future__ import annotations

import pytest
from conftest import make_candidate
from persistence.db import transaction
from persistence.errors import UniqueViolation
from persistence.repositories.candidate_repo import SqliteCandidateRepository
from persistence.repositories.outbox_repo import SqliteOutboxRepository


class InjectedFailure(Exception):
    """Stand-in for a failure injected after the state update + outbox enqueue."""


def test_enqueue_then_list_unpublished(repos):
    repos.outbox.enqueue("evt-1", "candidate.transitions", "cand-1", {"state": "IN_REVIEW"})
    unpub = repos.outbox.list_unpublished()
    assert len(unpub) == 1
    assert unpub[0].event_id == "evt-1"
    assert unpub[0].payload == {"state": "IN_REVIEW"}


def test_mark_published_removes_from_unpublished(repos):
    repos.outbox.enqueue("evt-1", "candidate.transitions", "cand-1", {"a": 1})
    assert repos.outbox.mark_published("evt-1") is True
    assert repos.outbox.list_unpublished() == []
    assert repos.outbox.mark_published("evt-1") is False  # already published


def test_duplicate_event_id_raises(repos):
    repos.outbox.enqueue("evt-1", "candidate.transitions", "cand-1", {})
    with pytest.raises(UniqueViolation):
        repos.outbox.enqueue("evt-1", "other.topic", "cand-1", {})


def test_outbox_atomicity_rolls_back_together(sqlite_conn):
    # R7: state update + outbox row in ONE transaction; a failure after the
    # update rolls back BOTH (no orphan outbox row, no half-applied state).
    cand = SqliteCandidateRepository(sqlite_conn)
    outbox = SqliteOutboxRepository(sqlite_conn)
    cand.create_candidate(make_candidate("cand-1", current_version=1, state="INGESTED"))

    with pytest.raises(InjectedFailure):
        with transaction(sqlite_conn):
            cand.update_candidate_with_cas("cand-1", 1, {"state": "IN_REVIEW"})
            outbox.enqueue("evt-1", "candidate.transitions", "cand-1", {"state": "IN_REVIEW"})
            raise InjectedFailure("boom after state update + outbox enqueue")

    after = cand.get_candidate("cand-1")
    assert after.state == "INGESTED"  # state rolled back
    assert after.current_version == 1
    assert outbox.list_unpublished() == []  # outbox row rolled back


def test_outbox_atomicity_commits_together(sqlite_conn):
    cand = SqliteCandidateRepository(sqlite_conn)
    outbox = SqliteOutboxRepository(sqlite_conn)
    cand.create_candidate(make_candidate("cand-1", current_version=1, state="INGESTED"))

    with transaction(sqlite_conn):
        cand.update_candidate_with_cas("cand-1", 1, {"state": "IN_REVIEW"})
        outbox.enqueue("evt-1", "candidate.transitions", "cand-1", {"state": "IN_REVIEW"})

    assert cand.get_candidate("cand-1").state == "IN_REVIEW"  # state committed
    assert len(outbox.list_unpublished()) == 1  # outbox row committed