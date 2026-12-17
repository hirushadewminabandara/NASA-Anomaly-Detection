"""AuditRepository (D4/D7): the append-only audit_log hash chain.

``append_audit`` computes ``event_hash = SHA256(previous_event_hash ||
canonical_event_payload)`` (parent 4.7), where ``previous_event_hash`` is the
latest row's ``event_hash`` (the empty-string sentinel ``""`` for the first
row) and the payload is canonical JSON per Appendix B.3 (D7). ``verify_chain``
recomputes every hash from the stored rows and checks the linkage, so any
tampering with a row is detected. The table is append-only (SQLite trigger +
in-memory AppendOnlyDict).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Protocol, runtime_checkable

from persistence.canonical import event_hash
from persistence.db import transaction
from persistence.errors import UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import AuditEvent

_INSERT_COLUMNS = (
    "event_id", "occurred_at", "actor_subject", "action", "entity_type", "entity_id",
    "evidence_hash", "model_versions", "config_hash", "payload_uri", "payload_sha256",
    "previous_event_hash", "event_hash", "merkle_root_id",
)


@runtime_checkable
class AuditRepository(Protocol):
    def append_audit(self, event: AuditEvent) -> AuditEvent: ...
    def get_audit_events(self) -> list[AuditEvent]: ...
    def verify_chain(self) -> bool: ...


def _row_to_event(row: sqlite3.Row) -> AuditEvent:
    return AuditEvent(
        event_id=row["event_id"],
        occurred_at=row["occurred_at"],
        actor_subject=row["actor_subject"],
        action=row["action"],
        entity_type=row["entity_type"],
        entity_id=row["entity_id"],
        payload_uri=row["payload_uri"],
        payload_sha256=row["payload_sha256"],
        previous_event_hash=row["previous_event_hash"],
        event_hash=row["event_hash"],
        evidence_hash=row["evidence_hash"],
        model_versions=json.loads(row["model_versions"]) if row["model_versions"] is not None else None,
        config_hash=row["config_hash"],
        merkle_root_id=row["merkle_root_id"],
        sequence=row["sequence"],
    )


def _audit_values(e: AuditEvent) -> tuple:
    return (
        e.event_id, e.occurred_at, e.actor_subject, e.action, e.entity_type, e.entity_id,
        e.evidence_hash,
        json.dumps(e.model_versions, ensure_ascii=False) if e.model_versions is not None else None,
        e.config_hash, e.payload_uri, e.payload_sha256, e.previous_event_hash, e.event_hash,
        e.merkle_root_id,
    )


def _audit_payload(e: AuditEvent) -> dict:
    """The canonical hashed payload: the event's content fields (excludes
    sequence, previous_event_hash - concatenated separately - and event_hash
    itself). Canonical JSON sorts keys, so dict order is irrelevant (D7)."""
    return {
        "event_id": e.event_id,
        "occurred_at": e.occurred_at,
        "actor_subject": e.actor_subject,
        "action": e.action,
        "entity_type": e.entity_type,
        "entity_id": e.entity_id,
        "evidence_hash": e.evidence_hash,
        "model_versions": e.model_versions,
        "config_hash": e.config_hash,
        "payload_uri": e.payload_uri,
        "payload_sha256": e.payload_sha256,
        "merkle_root_id": e.merkle_root_id,
    }


def verify_audit_chain(events: list[AuditEvent]) -> bool:
    """Recompute every event_hash + check the linkage. Shared by both
    backends so parity is structural. False on any tamper."""
    prev = ""
    for e in sorted(events, key=lambda x: (x.sequence is None, x.sequence)):
        payload = _audit_payload(e)
        recomputed = event_hash(e.previous_event_hash or "", payload)
        if e.event_hash != recomputed:
            return False
        if (e.previous_event_hash or "") != prev:
            return False
        prev = e.event_hash or ""
    return True


class SqliteAuditRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def append_audit(self, event: AuditEvent) -> AuditEvent:
        with transaction(self._conn) as conn:
            latest = conn.execute(
                "SELECT event_hash FROM audit_log ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            prev = latest["event_hash"] if latest is not None else ""
            stored = replace(event, previous_event_hash=prev, event_hash=event_hash(prev, _audit_payload(event)))
            try:
                cur = conn.execute(
                    f"INSERT INTO audit_log ({', '.join(_INSERT_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_INSERT_COLUMNS))})",
                    _audit_values(stored),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
            stored.sequence = cur.lastrowid
        return stored

    def get_audit_events(self) -> list[AuditEvent]:
        rows = self._conn.execute("SELECT * FROM audit_log ORDER BY sequence").fetchall()
        return [_row_to_event(r) for r in rows]

    def verify_chain(self) -> bool:
        return verify_audit_chain(self.get_audit_events())


class InMemoryAuditRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def append_audit(self, event: AuditEvent) -> AuditEvent:
        for existing in self._b.audit_log.values():
            if existing.event_id == event.event_id:
                raise UniqueViolation(
                    f"UNIQUE constraint failed: audit_log.event_id ({event.event_id!r})"
                )
        seq = self._b.next_audit_sequence()
        prev_event = self._b.audit_log.get(seq - 1)
        prev = prev_event.event_hash if (prev_event is not None and prev_event.event_hash) else ""
        stored = replace(
            event,
            previous_event_hash=prev,
            event_hash=event_hash(prev, _audit_payload(event)),
            sequence=seq,
        )
        # AppendOnlyDict: a NEW sequence key appends; re-set / delete raises.
        self._b.audit_log[seq] = stored
        return stored

    def get_audit_events(self) -> list[AuditEvent]:
        return sorted(self._b.audit_log.values(), key=lambda e: (e.sequence is None, e.sequence))

    def verify_chain(self) -> bool:
        return verify_audit_chain(self.get_audit_events())