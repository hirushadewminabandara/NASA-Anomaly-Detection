"""CandidateRepository (D4): create / get / CAS-update / list the candidates
table (parent 4.7). CAS semantics per D6: ``update_candidate_with_cas``
requires the expected entity version; a stale version raises
:class:`~persistence.errors.CASConflictError` carrying the authoritative
current version + state.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import Any, Protocol, runtime_checkable

from persistence.db import transaction, utc_now_iso
from persistence.errors import CASConflictError, UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import Candidate

#: Columns ``update_candidate_with_cas`` may change. candidate_id is the PK and
#: current_version / updated_at are method-managed. The whitelist blocks
#: injection AND invented columns (R11).
_UPDATABLE = frozenset(
    {
        "object_id", "internal_designation", "current_evidence_hash", "state",
        "ra_icrs_deg", "dec_icrs_deg", "healpix_nside64", "known_object_probability",
        "anomaly_score", "priority", "evidence_complete", "supersedes_candidate_id",
    }
)

_INSERT_COLUMNS = (
    "candidate_id", "object_id", "internal_designation", "current_version",
    "current_evidence_hash", "state", "ra_icrs_deg", "dec_icrs_deg",
    "healpix_nside64", "known_object_probability", "anomaly_score", "priority",
    "evidence_complete", "supersedes_candidate_id", "created_at", "updated_at",
)


@runtime_checkable
class CandidateRepository(Protocol):
    def create_candidate(self, candidate: Candidate) -> Candidate: ...
    def get_candidate(self, candidate_id: str) -> Candidate | None: ...
    def update_candidate_with_cas(
        self, candidate_id: str, expected_entity_version: int, updates: dict[str, Any]
    ) -> Candidate: ...
    def list_candidates(self, *, limit: int = 50, after: str | None = None) -> list[Candidate]: ...


def _row_to_candidate(row: sqlite3.Row) -> Candidate:
    return Candidate(
        candidate_id=row["candidate_id"],
        object_id=row["object_id"],
        internal_designation=row["internal_designation"],
        current_version=row["current_version"],
        current_evidence_hash=row["current_evidence_hash"],
        state=row["state"],
        ra_icrs_deg=row["ra_icrs_deg"],
        dec_icrs_deg=row["dec_icrs_deg"],
        healpix_nside64=row["healpix_nside64"],
        known_object_probability=row["known_object_probability"],
        anomaly_score=row["anomaly_score"],
        priority=row["priority"],
        evidence_complete=bool(row["evidence_complete"]),
        supersedes_candidate_id=row["supersedes_candidate_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _candidate_values(c: Candidate) -> tuple:
    return (
        c.candidate_id, c.object_id, c.internal_designation, c.current_version,
        c.current_evidence_hash, c.state, c.ra_icrs_deg, c.dec_icrs_deg,
        c.healpix_nside64, c.known_object_probability, c.anomaly_score, c.priority,
        int(c.evidence_complete), c.supersedes_candidate_id, c.created_at, c.updated_at,
    )


def _validate_updates(updates: dict[str, Any]) -> dict[str, Any]:
    unknown = set(updates) - _UPDATABLE
    if unknown:
        raise ValueError(
            f"update_candidate_with_cas: not updatable / invented column(s) {sorted(unknown)} (R11)"
        )
    return dict(updates)


class SqliteCandidateRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_candidate(self, candidate: Candidate) -> Candidate:
        with transaction(self._conn) as conn:
            try:
                conn.execute(
                    f"INSERT INTO candidates ({', '.join(_INSERT_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_INSERT_COLUMNS))})",
                    _candidate_values(candidate),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
        return candidate

    def get_candidate(self, candidate_id: str) -> Candidate | None:
        row = self._conn.execute(
            "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
        ).fetchone()
        return _row_to_candidate(row) if row is not None else None

    def update_candidate_with_cas(
        self, candidate_id: str, expected_entity_version: int, updates: dict[str, Any]
    ) -> Candidate:
        updates = _validate_updates(updates)
        with transaction(self._conn) as conn:
            row = conn.execute(
                "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"no candidate {candidate_id!r}")
            current = _row_to_candidate(row)
            if current.current_version != expected_entity_version:
                raise CASConflictError(current.current_version, current.state)
            sets = dict(updates)
            sets["current_version"] = current.current_version + 1
            sets["updated_at"] = utc_now_iso()
            params = [
                int(v) if col == "evidence_complete" and isinstance(v, bool) else v
                for col, v in sets.items()
            ]
            set_clause = ", ".join(f"{col} = ?" for col in sets)
            cur = conn.execute(
                f"UPDATE candidates SET {set_clause} "
                "WHERE candidate_id = ? AND current_version = ?",
                (*params, candidate_id, expected_entity_version),
            )
            if cur.rowcount == 0:  # race backstop (no-op under BEGIN IMMEDIATE)
                fresh = _row_to_candidate(
                    conn.execute(
                        "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
                    ).fetchone()
                )
                raise CASConflictError(fresh.current_version, fresh.state)
            return _row_to_candidate(
                conn.execute(
                    "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
                ).fetchone()
            )

    def list_candidates(self, *, limit: int = 50, after: str | None = None) -> list[Candidate]:
        if after is not None:
            rows = self._conn.execute(
                "SELECT * FROM candidates WHERE candidate_id > ? ORDER BY candidate_id LIMIT ?",
                (after, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM candidates ORDER BY candidate_id LIMIT ?", (limit,)
            ).fetchall()
        return [_row_to_candidate(r) for r in rows]


class InMemoryCandidateRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def create_candidate(self, candidate: Candidate) -> Candidate:
        for existing in self._b.candidates.values():
            if existing.internal_designation == candidate.internal_designation:
                raise UniqueViolation(
                    f"UNIQUE constraint failed: candidates.internal_designation "
                    f"({candidate.internal_designation!r})"
                )
        if candidate.candidate_id in self._b.candidates:
            raise UniqueViolation(
                f"UNIQUE constraint failed: candidates.candidate_id ({candidate.candidate_id!r})"
            )
        self._b.candidates[candidate.candidate_id] = replace(candidate)
        return candidate

    def get_candidate(self, candidate_id: str) -> Candidate | None:
        return self._b.candidates.get(candidate_id)

    def update_candidate_with_cas(
        self, candidate_id: str, expected_entity_version: int, updates: dict[str, Any]
    ) -> Candidate:
        updates = _validate_updates(updates)
        current = self._b.candidates.get(candidate_id)
        if current is None:
            raise KeyError(f"no candidate {candidate_id!r}")
        if current.current_version != expected_entity_version:
            raise CASConflictError(current.current_version, current.state)
        changes = dict(updates)
        changes["current_version"] = current.current_version + 1
        changes["updated_at"] = utc_now_iso()
        updated = replace(current, **changes)
        self._b.candidates[candidate_id] = updated
        return updated

    def list_candidates(self, *, limit: int = 50, after: str | None = None) -> list[Candidate]:
        items = sorted(self._b.candidates.values(), key=lambda c: c.candidate_id)
        if after is not None:
            items = [c for c in items if c.candidate_id > after]
        return items[:limit]