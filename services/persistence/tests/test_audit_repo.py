"""R8: AuditRepository hash chain. append_audit links each event to the
previous (empty-string sentinel for the first row) and hashes the canonical
payload; verify_chain recomputes and detects tampering. The table is
append-only."""

from __future__ import annotations

import sqlite3

import pytest
from conftest import make_audit_event
from persistence.errors import UniqueViolation
from persistence.repositories.audit_repo import InMemoryAuditRepository, SqliteAuditRepository


def test_append_links_and_hashes(repos):
    e1 = repos.audit.append_audit(make_audit_event("e1"))
    e2 = repos.audit.append_audit(make_audit_event("e2", action="candidate.updated"))
    assert e1.sequence is not None
    assert e1.previous_event_hash == ""  # empty-string sentinel for the first row
    assert e2.previous_event_hash == e1.event_hash  # linked
    assert e1.event_hash and e2.event_hash and e1.event_hash != e2.event_hash


def test_verify_chain_valid(repos):
    for i in range(3):
        repos.audit.append_audit(make_audit_event(f"e{i}", action=f"action.{i}"))
    assert repos.audit.verify_chain() is True


def test_duplicate_event_id_raises(repos):
    repos.audit.append_audit(make_audit_event("e1"))
    with pytest.raises(UniqueViolation):
        repos.audit.append_audit(make_audit_event("e1", action="different.action"))


def test_verify_chain_detects_tamper_sqlite(sqlite_conn):
    repo = SqliteAuditRepository(sqlite_conn)
    repo.append_audit(make_audit_event("e1"))
    repo.append_audit(make_audit_event("e2"))
    assert repo.verify_chain() is True
    # Simulate storage-level tampering that bypassed the append-only trigger:
    # drop the UPDATE trigger, alter a row's content, restore nothing.
    sqlite_conn.execute("DROP TRIGGER audit_log_immutable_update")
    sqlite_conn.execute("UPDATE audit_log SET action='tampered' WHERE event_id='e1'")
    assert repo.verify_chain() is False


def test_verify_chain_detects_tamper_inmemory(backend):
    repo = InMemoryAuditRepository(backend)
    e1 = repo.append_audit(make_audit_event("e1"))
    repo.append_audit(make_audit_event("e2"))
    assert repo.verify_chain() is True
    # Mutate the stored event's content in place (bypasses AppendOnlyDict's
    # __setitem__ guard, exactly like an out-of-band storage tamper would).
    e1.action = "tampered"
    assert repo.verify_chain() is False


def test_chain_break_on_link_tamper_inmemory(backend):
    repo = InMemoryAuditRepository(backend)
    repo.append_audit(make_audit_event("e1"))
    e2 = repo.append_audit(make_audit_event("e2"))
    assert repo.verify_chain() is True
    # Break the linkage: point e2 at a bogus previous hash.
    e2.previous_event_hash = "f" * 64
    assert repo.verify_chain() is False