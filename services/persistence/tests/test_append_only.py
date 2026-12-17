"""R3/AC4: audit_log and review_actions are append-only.

SQLite enforces it with BEFORE UPDATE / BEFORE DELETE triggers (the parent's
reject_append_only_mutation pattern); the in-memory backend enforces it with
AppendOnlyDict, raising the SAME domain error (AppendOnlyViolation)."""

from __future__ import annotations

import sqlite3

import pytest
from conftest import make_audit_event, make_candidate, make_review_action
from persistence.errors import AppendOnlyViolation
from persistence.repositories.audit_repo import InMemoryAuditRepository
from persistence.repositories.candidate_repo import SqliteCandidateRepository
from persistence.repositories.review_action_repo import (
    InMemoryReviewActionRepository,
    SqliteReviewActionRepository,
)

_APPEND_MSG = "cannot be updated or deleted"


def _insert_audit_raw(conn, event_id="e1"):
    conn.execute(
        "INSERT INTO audit_log (event_id, occurred_at, actor_subject, action, entity_type,"
        " entity_id, payload_uri, payload_sha256, event_hash) VALUES (?,?,?,?,?,?,?,?,?)",
        (event_id, "2026-01-01T00:00:00+00:00", "system", "act", "candidate", "c1", "uri", "ph", f"eh-{event_id}"),
    )


# ---- SQLite triggers (raw SQL) -------------------------------------------
def test_sqlite_audit_log_update_raises(sqlite_conn):
    _insert_audit_raw(sqlite_conn)
    with pytest.raises(sqlite3.IntegrityError) as ei:
        sqlite_conn.execute("UPDATE audit_log SET action='x' WHERE event_id='e1'")
    assert "append-only table audit_log" in str(ei.value)
    assert _APPEND_MSG in str(ei.value)


def test_sqlite_audit_log_delete_raises(sqlite_conn):
    _insert_audit_raw(sqlite_conn)
    with pytest.raises(sqlite3.IntegrityError) as ei:
        sqlite_conn.execute("DELETE FROM audit_log WHERE event_id='e1'")
    assert "append-only table audit_log" in str(ei.value)


def test_sqlite_review_actions_update_raises(sqlite_conn):
    SqliteCandidateRepository(sqlite_conn).create_candidate(make_candidate("cand-1"))
    SqliteReviewActionRepository(sqlite_conn).append_review_action(
        make_review_action("cand-1", idempotency_key="***")
    )
    with pytest.raises(sqlite3.IntegrityError) as ei:
        sqlite_conn.execute("UPDATE review_actions SET rationale='x'")
    assert "append-only table review_actions" in str(ei.value)


def test_sqlite_review_actions_delete_raises(sqlite_conn):
    SqliteCandidateRepository(sqlite_conn).create_candidate(make_candidate("cand-1"))
    SqliteReviewActionRepository(sqlite_conn).append_review_action(
        make_review_action("cand-1", idempotency_key="***")
    )
    with pytest.raises(sqlite3.IntegrityError) as ei:
        sqlite_conn.execute("DELETE FROM review_actions")
    assert "append-only table review_actions" in str(ei.value)


# ---- in-memory AppendOnlyDict (same domain error) -------------------------
def test_inmemory_audit_log_append_only(backend):
    repo = InMemoryAuditRepository(backend)
    event = repo.append_audit(make_audit_event("e1"))
    with pytest.raises(AppendOnlyViolation):
        backend.audit_log[event.sequence] = event  # UPDATE (re-set existing key)
    with pytest.raises(AppendOnlyViolation):
        del backend.audit_log[event.sequence]  # DELETE


def test_inmemory_review_actions_append_only(backend):
    repo = InMemoryReviewActionRepository(backend)
    action = repo.append_review_action(make_review_action("cand-1", idempotency_key="***"))
    with pytest.raises(AppendOnlyViolation):
        backend.review_actions[action.action_id] = action  # UPDATE
    with pytest.raises(AppendOnlyViolation):
        del backend.review_actions[action.action_id]  # DELETE


def test_inmemory_append_still_works(backend):
    # Legitimate appends (new keys) succeed on the append-only dicts.
    repo = InMemoryAuditRepository(backend)
    repo.append_audit(make_audit_event("e1"))
    repo.append_audit(make_audit_event("e2", action="candidate.updated"))
    assert len(repo.get_audit_events()) == 2