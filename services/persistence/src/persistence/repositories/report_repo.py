"""ReportRepository (D4): discovery reports + signoffs (parent 4.7 reports /
report_signoffs). ``update_report_state`` validates the transition against
the parent 2.9 reporting state machine and raises
:class:`~persistence.errors.InvalidStateTransition` on an out-of-edge move.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Protocol, runtime_checkable

from persistence.db import transaction, utc_now_iso
from persistence.errors import InvalidStateTransition, UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import Report, ReportSignoff

#: Parent 2.9 reporting state machine (REPORT_DRAFT .. ACKNOWLEDGED).
_REPORT_TRANSITIONS: dict[str, frozenset[str]] = {
    "REPORT_DRAFT": frozenset({"APPROVED"}),
    "APPROVED": frozenset({"SUBMITTING"}),
    "SUBMITTING": frozenset({"ACKNOWLEDGED", "FAILED", "UNKNOWN"}),
    "FAILED": frozenset({"APPROVED"}),
    "UNKNOWN": frozenset({"ACKNOWLEDGED", "APPROVED"}),
    "ACKNOWLEDGED": frozenset(),
}

_REPORT_COLUMNS = (
    "report_id", "candidate_id", "report_version", "state", "evidence_hash",
    "package_json", "package_sha256", "correlation_id", "registry_report_id",
    "official_designation", "receipt_uri", "created_at", "updated_at",
)

_SIGNOFF_COLUMNS = (
    "signoff_id", "report_id", "signer_subject", "signer_role",
    "signed_package_sha256", "statement", "signed_at",
)


@runtime_checkable
class ReportRepository(Protocol):
    def create_report(self, report: Report) -> Report: ...
    def get_report(self, report_id: str) -> Report | None: ...
    def update_report_state(self, report_id: str, new_state: str) -> Report: ...
    def record_signoff(self, signoff: ReportSignoff) -> ReportSignoff: ...
    def get_signoffs(self, report_id: str) -> list[ReportSignoff]: ...


def _row_to_report(row: sqlite3.Row) -> Report:
    return Report(
        report_id=row["report_id"],
        candidate_id=row["candidate_id"],
        report_version=row["report_version"],
        state=row["state"],
        evidence_hash=row["evidence_hash"],
        package_json=json.loads(row["package_json"]),
        correlation_id=row["correlation_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        package_sha256=row["package_sha256"],
        registry_report_id=row["registry_report_id"],
        official_designation=row["official_designation"],
        receipt_uri=row["receipt_uri"],
    )


def _report_values(r: Report) -> tuple:
    return (
        r.report_id, r.candidate_id, r.report_version, r.state, r.evidence_hash,
        json.dumps(r.package_json, ensure_ascii=False), r.package_sha256, r.correlation_id,
        r.registry_report_id, r.official_designation, r.receipt_uri, r.created_at, r.updated_at,
    )


def _row_to_signoff(row: sqlite3.Row) -> ReportSignoff:
    return ReportSignoff(
        signoff_id=row["signoff_id"],
        report_id=row["report_id"],
        signer_subject=row["signer_subject"],
        signer_role=row["signer_role"],
        signed_package_sha256=row["signed_package_sha256"],
        statement=row["statement"],
        signed_at=row["signed_at"],
    )


def _signoff_values(s: ReportSignoff) -> tuple:
    return (
        s.signoff_id, s.report_id, s.signer_subject, s.signer_role,
        s.signed_package_sha256, s.statement, s.signed_at,
    )


def _validate_transition(current_state: str, new_state: str) -> None:
    allowed = _REPORT_TRANSITIONS.get(current_state)
    if allowed is None or new_state not in allowed:
        raise InvalidStateTransition(
            f"report state {current_state!r} -> {new_state!r} is not a valid "
            "transition (parent 2.9 reporting state machine)"
        )


class SqliteReportRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_report(self, report: Report) -> Report:
        with transaction(self._conn) as conn:
            try:
                conn.execute(
                    f"INSERT INTO reports ({', '.join(_REPORT_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_REPORT_COLUMNS))})",
                    _report_values(report),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
        return report

    def get_report(self, report_id: str) -> Report | None:
        row = self._conn.execute("SELECT * FROM reports WHERE report_id = ?", (report_id,)).fetchone()
        return _row_to_report(row) if row is not None else None

    def update_report_state(self, report_id: str, new_state: str) -> Report:
        with transaction(self._conn) as conn:
            row = conn.execute("SELECT * FROM reports WHERE report_id = ?", (report_id,)).fetchone()
            if row is None:
                raise KeyError(f"no report {report_id!r}")
            current = _row_to_report(row)
            _validate_transition(current.state, new_state)
            now = utc_now_iso()
            conn.execute(
                "UPDATE reports SET state = ?, updated_at = ? WHERE report_id = ?",
                (new_state, now, report_id),
            )
            return replace(current, state=new_state, updated_at=now)

    def record_signoff(self, signoff: ReportSignoff) -> ReportSignoff:
        with transaction(self._conn) as conn:
            try:
                conn.execute(
                    f"INSERT INTO report_signoffs ({', '.join(_SIGNOFF_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_SIGNOFF_COLUMNS))})",
                    _signoff_values(signoff),
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
        return signoff

    def get_signoffs(self, report_id: str) -> list[ReportSignoff]:
        rows = self._conn.execute(
            "SELECT * FROM report_signoffs WHERE report_id = ? ORDER BY signed_at, signoff_id",
            (report_id,),
        ).fetchall()
        return [_row_to_signoff(r) for r in rows]


class InMemoryReportRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def create_report(self, report: Report) -> Report:
        for existing in self._b.reports.values():
            if existing.correlation_id == report.correlation_id:
                raise UniqueViolation(
                    f"UNIQUE constraint failed: reports.correlation_id ({report.correlation_id!r})"
                )
            if existing.candidate_id == report.candidate_id and existing.report_version == report.report_version:
                raise UniqueViolation(
                    "UNIQUE constraint failed: reports (candidate_id, report_version)"
                )
        if report.report_id in self._b.reports:
            raise UniqueViolation(f"UNIQUE constraint failed: reports.report_id ({report.report_id!r})")
        self._b.reports[report.report_id] = replace(report)
        return report

    def get_report(self, report_id: str) -> Report | None:
        return self._b.reports.get(report_id)

    def update_report_state(self, report_id: str, new_state: str) -> Report:
        current = self._b.reports.get(report_id)
        if current is None:
            raise KeyError(f"no report {report_id!r}")
        _validate_transition(current.state, new_state)
        updated = replace(current, state=new_state, updated_at=utc_now_iso())
        self._b.reports[report_id] = updated
        return updated

    def record_signoff(self, signoff: ReportSignoff) -> ReportSignoff:
        if signoff.report_id not in self._b.reports:
            # Foreign-key guard (reports.report_id); SQLite enforces via FK.
            raise KeyError(f"no report {signoff.report_id!r} to sign off")
        if signoff.signoff_id in self._b.report_signoffs:
            raise UniqueViolation(
                f"UNIQUE constraint failed: report_signoffs.signoff_id ({signoff.signoff_id!r})"
            )
        self._b.report_signoffs[signoff.signoff_id] = replace(signoff)
        return signoff

    def get_signoffs(self, report_id: str) -> list[ReportSignoff]:
        items = [s for s in self._b.report_signoffs.values() if s.report_id == report_id]
        return sorted(items, key=lambda s: (s.signed_at, s.signoff_id))