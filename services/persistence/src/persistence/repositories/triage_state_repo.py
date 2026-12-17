"""TriageStateRepository (D4): the triage_state table (parent 4.7) with a
lease compare-and-swap on ``lease_version``. ``entity_version`` is carried
here; the candidate CAS (update_candidate_with_cas) targets the candidate's
``current_version`` - keeping the two in step is a wiring-tract concern.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Any, Protocol, runtime_checkable

from persistence.db import transaction, utc_now_iso
from persistence.errors import CASConflictError
from persistence.in_memory import InMemoryBackend
from persistence.models import TriageState

_COLUMNS = (
    "candidate_id", "entity_version", "queue_tier", "priority", "lease_owner",
    "lease_expires_at", "lease_version", "policy_version", "explanation_codes", "updated_at",
)


@runtime_checkable
class TriageStateRepository(Protocol):
    def get_triage_state(self, candidate_id: str) -> TriageState | None: ...
    def upsert_triage_state(
        self, state: TriageState, expected_lease_version: int | None = None
    ) -> TriageState: ...


def _row_to_state(row: sqlite3.Row) -> TriageState:
    return TriageState(
        candidate_id=row["candidate_id"],
        entity_version=row["entity_version"],
        queue_tier=row["queue_tier"],
        priority=row["priority"],
        lease_owner=row["lease_owner"],
        lease_expires_at=row["lease_expires_at"],
        lease_version=row["lease_version"],
        policy_version=row["policy_version"],
        explanation_codes=json.loads(row["explanation_codes"]),
        updated_at=row["updated_at"],
    )


def _state_values(s: TriageState) -> tuple:
    return (
        s.candidate_id, s.entity_version, s.queue_tier, s.priority, s.lease_owner,
        s.lease_expires_at, s.lease_version, s.policy_version,
        json.dumps(s.explanation_codes, ensure_ascii=False), s.updated_at,
    )


class SqliteTriageStateRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get_triage_state(self, candidate_id: str) -> TriageState | None:
        row = self._conn.execute(
            "SELECT * FROM triage_state WHERE candidate_id = ?", (candidate_id,)
        ).fetchone()
        return _row_to_state(row) if row is not None else None

    def upsert_triage_state(
        self, state: TriageState, expected_lease_version: int | None = None
    ) -> TriageState:
        with transaction(self._conn) as conn:
            row = conn.execute(
                "SELECT * FROM triage_state WHERE candidate_id = ?", (state.candidate_id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    f"INSERT INTO triage_state ({', '.join(_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                    _state_values(replace(state, updated_at=state.updated_at or utc_now_iso())),
                )
                return state
            existing = _row_to_state(row)
            if expected_lease_version is not None and existing.lease_version != expected_lease_version:
                raise CASConflictError(
                    existing.lease_version, existing.lease_owner or existing.queue_tier
                )
            lease_version = (
                existing.lease_version + 1 if expected_lease_version is not None else state.lease_version
            )
            updated = replace(
                state, lease_version=lease_version, updated_at=state.updated_at or utc_now_iso()
            )
            conn.execute(
                "UPDATE triage_state SET entity_version = ?, queue_tier = ?, priority = ?, "
                "lease_owner = ?, lease_expires_at = ?, lease_version = ?, policy_version = ?, "
                "explanation_codes = ?, updated_at = ? WHERE candidate_id = ?",
                (updated.entity_version, updated.queue_tier, updated.priority, updated.lease_owner,
                 updated.lease_expires_at, updated.lease_version, updated.policy_version,
                 json.dumps(updated.explanation_codes, ensure_ascii=False), updated.updated_at,
                 updated.candidate_id),
            )
            return updated


class InMemoryTriageStateRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def get_triage_state(self, candidate_id: str) -> TriageState | None:
        return self._b.triage_state.get(candidate_id)

    def upsert_triage_state(
        self, state: TriageState, expected_lease_version: int | None = None
    ) -> TriageState:
        existing = self._b.triage_state.get(state.candidate_id)
        if existing is None:
            created = replace(state, updated_at=state.updated_at or utc_now_iso())
            self._b.triage_state[state.candidate_id] = created
            return created
        if expected_lease_version is not None and existing.lease_version != expected_lease_version:
            raise CASConflictError(existing.lease_version, existing.lease_owner or existing.queue_tier)
        lease_version = (
            existing.lease_version + 1 if expected_lease_version is not None else state.lease_version
        )
        updated = replace(state, lease_version=lease_version, updated_at=state.updated_at or utc_now_iso())
        self._b.triage_state[state.candidate_id] = updated
        return updated