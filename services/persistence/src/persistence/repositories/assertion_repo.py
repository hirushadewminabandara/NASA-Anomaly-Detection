"""CandidateAssertionRepository (D4): immutable, versioned assertions
(parent 4.7 candidate_assertions). Appending an assertion is the immutable
version bump on the candidate - it sets ``current_version`` /
``current_evidence_hash`` to the new assertion's values. ``evidence_hash``
is STORED as passed in (R14); this package never computes it.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Protocol, runtime_checkable

from persistence.db import transaction, utc_now_iso
from persistence.errors import UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import CandidateAssertion

_JSON_FIELDS = ("detection_summary", "scores", "provisional_class", "provenance")

_COLUMNS = (
    "assertion_id", "candidate_id", "version", "evidence_hash", "run_id",
    "detection_summary", "scores", "provisional_class", "provenance",
    "replay_manifest_uri", "created_at",
)


@runtime_checkable
class CandidateAssertionRepository(Protocol):
    def append_assertion(self, assertion: CandidateAssertion) -> CandidateAssertion: ...
    def get_assertions_by_candidate(self, candidate_id: str) -> list[CandidateAssertion]: ...


def _row_to_assertion(row: sqlite3.Row) -> CandidateAssertion:
    return CandidateAssertion(
        assertion_id=row["assertion_id"],
        candidate_id=row["candidate_id"],
        version=row["version"],
        evidence_hash=row["evidence_hash"],
        run_id=row["run_id"],
        detection_summary=json.loads(row["detection_summary"]),
        scores=json.loads(row["scores"]),
        provisional_class=json.loads(row["provisional_class"]),
        provenance=json.loads(row["provenance"]),
        replay_manifest_uri=row["replay_manifest_uri"],
        created_at=row["created_at"],
    )


def _assertion_values(a: CandidateAssertion) -> tuple:
    return (
        a.assertion_id, a.candidate_id, a.version, a.evidence_hash, a.run_id,
        json.dumps(a.detection_summary, ensure_ascii=False),
        json.dumps(a.scores, ensure_ascii=False),
        json.dumps(a.provisional_class, ensure_ascii=False),
        json.dumps(a.provenance, ensure_ascii=False),
        a.replay_manifest_uri, a.created_at,
    )


class SqliteCandidateAssertionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def append_assertion(self, assertion: CandidateAssertion) -> CandidateAssertion:
        with transaction(self._conn) as conn:
            try:
                conn.execute(
                    f"INSERT INTO candidate_assertions ({', '.join(_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                    _assertion_values(assertion),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
            # Immutable version bump: the new assertion is authoritative.
            conn.execute(
                "UPDATE candidates SET current_version = ?, current_evidence_hash = ?, "
                "updated_at = ? WHERE candidate_id = ?",
                (assertion.version, assertion.evidence_hash, utc_now_iso(), assertion.candidate_id),
            )
        return assertion

    def get_assertions_by_candidate(self, candidate_id: str) -> list[CandidateAssertion]:
        rows = self._conn.execute(
            "SELECT * FROM candidate_assertions WHERE candidate_id = ? ORDER BY version",
            (candidate_id,),
        ).fetchall()
        return [_row_to_assertion(r) for r in rows]


class InMemoryCandidateAssertionRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def append_assertion(self, assertion: CandidateAssertion) -> CandidateAssertion:
        for existing in self._b.assertions.values():
            if existing.candidate_id == assertion.candidate_id:
                if existing.version == assertion.version:
                    raise UniqueViolation(
                        "UNIQUE constraint failed: candidate_assertions (candidate_id, version)"
                    )
                if existing.evidence_hash == assertion.evidence_hash:
                    raise UniqueViolation(
                        "UNIQUE constraint failed: candidate_assertions (candidate_id, evidence_hash)"
                    )
        if assertion.assertion_id in self._b.assertions:
            raise UniqueViolation(
                f"UNIQUE constraint failed: candidate_assertions.assertion_id ({assertion.assertion_id!r})"
            )
        self._b.assertions[assertion.assertion_id] = replace(assertion)
        candidate = self._b.candidates.get(assertion.candidate_id)
        if candidate is not None:
            self._b.candidates[assertion.candidate_id] = replace(
                candidate,
                current_version=assertion.version,
                current_evidence_hash=assertion.evidence_hash,
                updated_at=utc_now_iso(),
            )
        return assertion

    def get_assertions_by_candidate(self, candidate_id: str) -> list[CandidateAssertion]:
        items = [a for a in self._b.assertions.values() if a.candidate_id == candidate_id]
        return sorted(items, key=lambda a: a.version)