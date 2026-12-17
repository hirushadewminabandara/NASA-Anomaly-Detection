"""ReviewActionRepository (D4): append-only review actions (parent 4.7
review_actions) with per-actor idempotency (D6/R6). ``(actor_subject,
idempotency_key)`` is UNIQUE: a replay with the SAME body returns the
recorded action (idempotent, parent 5.3 Idempotency-Key contract); a replay
with a DIFFERENT body raises :class:`DuplicateIdempotencyKey`. The table is
append-only (SQLite trigger + in-memory AppendOnlyDict).
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import Protocol, runtime_checkable

from persistence.db import transaction
from persistence.errors import DuplicateIdempotencyKey, UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import ReviewAction

_COLUMNS = (
    "action_id", "candidate_id", "actor_subject", "actor_role", "action_type",
    "from_state", "to_state", "entity_version", "evidence_hash", "rationale",
    "idempotency_key", "created_at",
)

#: The action BODY compared for idempotent replay (the key itself is
#: (actor_subject, idempotency_key); action_id / created_at are generated).
_BODY_FIELDS = (
    "candidate_id", "actor_role", "action_type", "from_state", "to_state",
    "entity_version", "evidence_hash", "rationale",
)


@runtime_checkable
class ReviewActionRepository(Protocol):
    def append_review_action(self, action: ReviewAction) -> ReviewAction: ...
    def get_review_actions(self, candidate_id: str) -> list[ReviewAction]: ...


def _row_to_action(row: sqlite3.Row) -> ReviewAction:
    return ReviewAction(
        action_id=row["action_id"],
        candidate_id=row["candidate_id"],
        actor_subject=row["actor_subject"],
        actor_role=row["actor_role"],
        action_type=row["action_type"],
        from_state=row["from_state"],
        to_state=row["to_state"],
        entity_version=row["entity_version"],
        evidence_hash=row["evidence_hash"],
        rationale=row["rationale"],
        idempotency_key=row["idempotency_key"],
        created_at=row["created_at"],
    )


def _action_values(a: ReviewAction) -> tuple:
    return (
        a.action_id, a.candidate_id, a.actor_subject, a.actor_role, a.action_type,
        a.from_state, a.to_state, a.entity_version, a.evidence_hash, a.rationale,
        a.idempotency_key, a.created_at,
    )


def _same_body(a: ReviewAction, b: ReviewAction) -> bool:
    return all(getattr(a, f) == getattr(b, f) for f in _BODY_FIELDS)


class SqliteReviewActionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def append_review_action(self, action: ReviewAction) -> ReviewAction:
        with transaction(self._conn) as conn:
            existing = conn.execute(
                "SELECT * FROM review_actions WHERE actor_subject = ? AND idempotency_key = ?",
                (action.actor_subject, action.idempotency_key),
            ).fetchone()
            if existing is not None:
                recorded = _row_to_action(existing)
                if _same_body(recorded, action):
                    return recorded  # idempotent replay (R6)
                raise DuplicateIdempotencyKey(
                    f"(actor_subject={action.actor_subject!r}, "
                    f"idempotency_key={action.idempotency_key!r}) already used with a "
                    "different body (parent 5.3)"
                )
            try:
                conn.execute(
                    f"INSERT INTO review_actions ({', '.join(_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                    _action_values(action),
                )
            except sqlite3.IntegrityError as exc:
                # Race on the (actor, key) unique constraint -> idempotency
                # conflict; anything else (e.g. action_id PK) is a unique violation.
                if "idempotency_key" in str(exc):
                    raise DuplicateIdempotencyKey(str(exc)) from exc
                raise UniqueViolation(str(exc)) from exc
        return action

    def get_review_actions(self, candidate_id: str) -> list[ReviewAction]:
        rows = self._conn.execute(
            "SELECT * FROM review_actions WHERE candidate_id = ? ORDER BY created_at, action_id",
            (candidate_id,),
        ).fetchall()
        return [_row_to_action(r) for r in rows]


class InMemoryReviewActionRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def append_review_action(self, action: ReviewAction) -> ReviewAction:
        for existing in self._b.review_actions.values():
            if (
                existing.actor_subject == action.actor_subject
                and existing.idempotency_key == action.idempotency_key
            ):
                if _same_body(existing, action):
                    return existing  # idempotent replay (R6)
                raise DuplicateIdempotencyKey(
                    f"(actor_subject={action.actor_subject!r}, "
                    f"idempotency_key={action.idempotency_key!r}) already used with a "
                    "different body (parent 5.3)"
                )
        if action.action_id in self._b.review_actions:
            raise UniqueViolation(
                f"UNIQUE constraint failed: review_actions.action_id ({action.action_id!r})"
            )
        # AppendOnlyDict: a NEW key appends; re-setting an existing key or any
        # delete raises AppendOnlyViolation (the in-memory append-only guard).
        self._b.review_actions[action.action_id] = replace(action)
        return action

    def get_review_actions(self, candidate_id: str) -> list[ReviewAction]:
        items = [a for a in self._b.review_actions.values() if a.candidate_id == candidate_id]
        return sorted(items, key=lambda a: (a.created_at, a.action_id))