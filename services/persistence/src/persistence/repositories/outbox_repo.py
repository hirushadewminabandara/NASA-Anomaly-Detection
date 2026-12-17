"""OutboxRepository (D4/D8): the transactional-outbox handoff (parent 4.7
outbox, section 2.9 "every transition shall be a database transaction with an
outbox row"). A row is enqueued inside the SAME transaction as the state
transition it announces; a future Kafka publisher service consumes
``list_unpublished`` / ``mark_published``. No publisher exists in this tract
(D9) - the outbox row IS the handoff point.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Protocol, runtime_checkable

from persistence.db import transaction, utc_now_iso
from persistence.errors import UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import OutboxEvent

_COLUMNS = ("event_id", "topic", "partition_key", "payload", "created_at", "published_at")


@runtime_checkable
class OutboxRepository(Protocol):
    def enqueue(self, event_id: str, topic: str, partition_key: str, payload: dict[str, Any]) -> OutboxEvent: ...
    def list_unpublished(self) -> list[OutboxEvent]: ...
    def mark_published(self, event_id: str) -> bool: ...


def _row_to_event(row: sqlite3.Row) -> OutboxEvent:
    return OutboxEvent(
        event_id=row["event_id"],
        topic=row["topic"],
        partition_key=row["partition_key"],
        payload=json.loads(row["payload"]),
        created_at=row["created_at"],
        published_at=row["published_at"],
    )


def _event_values(e: OutboxEvent) -> tuple:
    return (
        e.event_id, e.topic, e.partition_key,
        json.dumps(e.payload, ensure_ascii=False), e.created_at, e.published_at,
    )


class SqliteOutboxRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def enqueue(self, event_id: str, topic: str, partition_key: str, payload: dict[str, Any]) -> OutboxEvent:
        event = OutboxEvent(
            event_id=event_id, topic=topic, partition_key=partition_key,
            payload=payload, created_at=utc_now_iso(), published_at=None,
        )
        with transaction(self._conn) as conn:
            try:
                conn.execute(
                    f"INSERT INTO outbox ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' * len(_COLUMNS))})",
                    _event_values(event),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
        return event

    def list_unpublished(self) -> list[OutboxEvent]:
        rows = self._conn.execute(
            "SELECT * FROM outbox WHERE published_at IS NULL ORDER BY created_at, event_id"
        ).fetchall()
        return [_row_to_event(r) for r in rows]

    def mark_published(self, event_id: str) -> bool:
        with transaction(self._conn) as conn:
            cur = conn.execute(
                "UPDATE outbox SET published_at = ? WHERE event_id = ? AND published_at IS NULL",
                (utc_now_iso(), event_id),
            )
            return cur.rowcount > 0


class InMemoryOutboxRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def enqueue(self, event_id: str, topic: str, partition_key: str, payload: dict[str, Any]) -> OutboxEvent:
        if event_id in self._b.outbox:
            raise UniqueViolation(f"UNIQUE constraint failed: outbox.event_id ({event_id!r})")
        event = OutboxEvent(
            event_id=event_id, topic=topic, partition_key=partition_key,
            payload=payload, created_at=utc_now_iso(), published_at=None,
        )
        self._b.outbox[event_id] = event
        return event

    def list_unpublished(self) -> list[OutboxEvent]:
        items = [e for e in self._b.outbox.values() if e.published_at is None]
        return sorted(items, key=lambda e: (e.created_at, e.event_id))

    def mark_published(self, event_id: str) -> bool:
        event = self._b.outbox.get(event_id)
        if event is None or event.published_at is not None:
            return False
        from dataclasses import replace
        self._b.outbox[event_id] = replace(event, published_at=utc_now_iso())
        return True