"""R10 / AC9: the in-memory backend matches the SQLite backend on the parity
surface - CAS conflicts, idempotency, the audit hash chain, unique
constraints, and append-only enforcement. Each test runs the SAME scenario
against BOTH backends and asserts identical observable results.

Append-only note: the in-memory backend raises the domain error
``AppendOnlyViolation``; the SQLite backend's trigger raises
``sqlite3.IntegrityError``. Both REJECT the mutation (behavioral parity); the
error type differs because the enforcement mechanism differs (dict guard vs
SQL trigger).
"""

from __future__ import annotations

import sqlite3

import pytest
from conftest import make_audit_event, make_candidate, make_review_action
from persistence.errors import (
    AppendOnlyViolation,
    CASConflictError,
    DuplicateIdempotencyKey,
    UniqueViolation,
)
from persistence.repositories.audit_repo import InMemoryAuditRepository, SqliteAuditRepository
from persistence.repositories.candidate_repo import InMemoryCandidateRepository, SqliteCandidateRepository
from persistence.repositories.review_action_repo import (
    InMemoryReviewActionRepository,
    SqliteReviewActionRepository,
)


def test_cas_parity(sqlite_conn, backend):
    sq = SqliteCandidateRepository(sqlite_conn)
    mem = InMemoryCandidateRepository(backend)
    results = {}
    for name, repo in (("sqlite", sq), ("in_memory", mem)):
        repo.create_candidate(make_candidate("cand-1", current_version=1, state="INGESTED"))
        updated = repo.update_candidate_with_cas("cand-1", 1, {"state": "IN_REVIEW"})
        results[name] = (updated.current_version, updated.state)
        with pytest.raises(CASConflictError) as ei:
            repo.update_candidate_with_cas("cand-1", 1, {"state": "X"})  # stale
        results[name + "_conflict"] = (ei.value.current_version, ei.value.current_state)
    assert results["sqlite"] == results["in_memory"] == (2, "IN_REVIEW")
    assert results["sqlite_conflict"] == results["in_memory_conflict"] == (2, "IN_REVIEW")


def test_idempotency_parity(sqlite_conn, backend):
    for cid in ("cand-1",):
        SqliteCandidateRepository(sqlite_conn).create_candidate(make_candidate(cid))
        InMemoryCandidateRepository(backend).create_candidate(make_candidate(cid))
    sq = SqliteReviewActionRepository(sqlite_conn)
    mem = InMemoryReviewActionRepository(backend)
    idem = "idem-parity"
    outcomes = {}
    for name, repo in (("sqlite", sq), ("in_memory", mem)):
        first = repo.append_review_action(
            make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="same")
        )
        replay = repo.append_review_action(
            make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="same")
        )
        outcomes[name + "_replay"] = replay.action_id == first.action_id
        try:
            repo.append_review_action(
                make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="DIFFERENT")
            )
            outcomes[name + "_conflict"] = "no-raise"
        except DuplicateIdempotencyKey:
            outcomes[name + "_conflict"] = "DuplicateIdempotencyKey"
    assert outcomes["sqlite_replay"] is True and outcomes["in_memory_replay"] is True
    assert outcomes["sqlite_conflict"] == outcomes["in_memory_conflict"] == "DuplicateIdempotencyKey"


def test_audit_chain_parity(sqlite_conn, backend):
    sq = SqliteAuditRepository(sqlite_conn)
    mem = InMemoryAuditRepository(backend)
    sq_events = [sq.append_audit(make_audit_event(f"e{i}", action=f"a.{i}")) for i in range(3)]
    mem_events = [mem.append_audit(make_audit_event(f"e{i}", action=f"a.{i}")) for i in range(3)]
    # Identical inputs -> identical hash chain on both backends.
    assert [e.event_hash for e in sq_events] == [e.event_hash for e in mem_events]
    assert [e.previous_event_hash for e in sq_events] == [e.previous_event_hash for e in mem_events]
    assert sq.verify_chain() is True
    assert mem.verify_chain() is True


def test_unique_constraint_parity(sqlite_conn, backend):
    for repo in (SqliteCandidateRepository(sqlite_conn), InMemoryCandidateRepository(backend)):
        repo.create_candidate(make_candidate("cand-1", internal_designation="ASTRA-DUP"))
        with pytest.raises(UniqueViolation):
            repo.create_candidate(make_candidate("cand-2", internal_designation="ASTRA-DUP"))


def test_append_only_parity(sqlite_conn, backend):
    # In-memory: AppendOnlyViolation. SQLite: trigger -> IntegrityError.
    # Both reject the mutation and leave the row unchanged.
    mem = InMemoryAuditRepository(backend)
    e = mem.append_audit(make_audit_event("e1"))
    with pytest.raises(AppendOnlyViolation):
        backend.audit_log[e.sequence] = e
    assert len(mem.get_audit_events()) == 1

    sq = SqliteAuditRepository(sqlite_conn)
    sq.append_audit(make_audit_event("e1"))
    with pytest.raises(sqlite3.IntegrityError):
        sqlite_conn.execute("UPDATE audit_log SET action='x'")
    assert len(sq.get_audit_events()) == 1