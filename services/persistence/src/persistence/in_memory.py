"""Shared dict-based in-memory backend (PHASE2_PERSISTENCE_SCOPE.md D5).

The in-memory repository implementations store their rows here (one dict per
section 4.7 table, keyed by primary key) so a single backend instance is the
consistent store for all in-memory repos in a test. The in-memory repos
enforce the SAME observable semantics as the SQLite backend - CAS conflicts,
append-only violations, idempotency, the audit hash chain, and unique
constraints - raising the SAME error types (R10 parity).

Foreign-key enforcement is a SQLite-backend concern (the parent's FK
constraints); the parity surface (R10) is CAS / append-only / idempotency /
hash chain / unique constraints, which the in-memory backend reproduces in
code.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from persistence.errors import AppendOnlyViolation
from persistence.models import (
    AuditEvent,
    Candidate,
    CandidateAssertion,
    CatalogMatch,
    OutboxEvent,
    Report,
    ReportSignoff,
    ReviewAction,
    TriageState,
)


class AppendOnlyDict(dict):
    """A dict that rejects in-place UPDATE and DELETE, raising
    :class:`~persistence.errors.AppendOnlyViolation` - the in-memory mirror
    of the SQLite append-only triggers on audit_log / review_actions
    (PHASE2_PERSISTENCE_SCOPE.md D3). Legitimate appends (new keys) succeed;
    re-setting an existing key (UPDATE) or deleting any key (DELETE) is an
    append-only violation, surfaced as the SAME domain error the layer uses.
    """

    def __init__(self, table: str, *args, **kwargs) -> None:
        self._table = table
        super().__init__(*args, **kwargs)

    def __setitem__(self, key, value):
        if key in self:
            raise AppendOnlyViolation(
                f"append-only table {self._table} cannot be updated or deleted"
            )
        super().__setitem__(key, value)

    def __delitem__(self, key):
        raise AppendOnlyViolation(
            f"append-only table {self._table} cannot be updated or deleted"
        )


@dataclass
class InMemoryBackend:
    """Dict-per-table store shared by the in-memory repositories."""

    candidates: dict[str, Candidate] = field(default_factory=dict)
    assertions: dict[str, CandidateAssertion] = field(default_factory=dict)
    catalog_matches: dict[str, CatalogMatch] = field(default_factory=dict)
    triage_state: dict[str, TriageState] = field(default_factory=dict)
    review_actions: dict[str, ReviewAction] = field(
        default_factory=lambda: AppendOnlyDict("review_actions")
    )
    reports: dict[str, Report] = field(default_factory=dict)
    report_signoffs: dict[str, ReportSignoff] = field(default_factory=dict)
    audit_log: dict[int, AuditEvent] = field(
        default_factory=lambda: AppendOnlyDict("audit_log")
    )  # keyed by sequence
    outbox: dict[str, OutboxEvent] = field(default_factory=dict)
    _audit_sequence: int = field(default=0, repr=False)

    def next_audit_sequence(self) -> int:
        """Monotonic audit_log.sequence (the AUTOINCREMENT equivalent)."""
        self._audit_sequence += 1
        return self._audit_sequence

    def latest_audit_sequence(self) -> int:
        return self._audit_sequence