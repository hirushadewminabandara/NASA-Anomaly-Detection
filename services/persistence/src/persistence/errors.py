"""Persistence domain errors (PHASE2_PERSISTENCE_SCOPE.md D6).

The in-memory and SQLite repository backends raise the SAME error types on
the same conditions, so callers cannot tell which backend is behind them
(R10 parity).
"""

from __future__ import annotations


class PersistenceError(RuntimeError):
    """Base class for persistence-layer failures."""


class CASConflictError(PersistenceError):
    """Compare-and-swap conflict: the expected entity version is stale.

    Carries ``current_version`` + ``current_state`` so a caller (e.g. the web
    BFF) can surface a 409 with the authoritative values (parent 2.6 / 5.1
    If-Match semantics). Raised by ``update_candidate_with_cas`` when the
    stored version does not match ``expected_entity_version``.
    """

    def __init__(self, current_version: int, current_state: str, *, message: str | None = None) -> None:
        self.current_version = current_version
        self.current_state = current_state
        super().__init__(
            message
            or f"CAS conflict: expected_entity_version is stale "
            f"(current_version={current_version}, current_state={current_state!r})"
        )


class AppendOnlyViolation(PersistenceError):
    """UPDATE/DELETE attempted on an append-only table.

    ``audit_log`` and ``review_actions`` are append-only (parent 4.7
    ``reject_append_only_mutation``). The SQLite backend raises this from the
    append-only triggers (converted from the trigger's RAISE(ABORT)); the
    in-memory backend raises it directly. Corrections are NEW rows, never
    mutations of existing ones.
    """


class DuplicateIdempotencyKey(PersistenceError):
    """A replay of ``(actor_subject, idempotency_key)`` with a DIFFERENT body.

    Same key + same body returns the recorded result (idempotent replay,
    parent 5.3 Idempotency-Key contract); same key + a different body is a
    conflict, never a silent overwrite. The same key under a different actor
    is allowed (the uniqueness is per-actor).
    """


class InvalidStateTransition(PersistenceError):
    """A candidate/report state transition not allowed by the parent 2.9
    state machine (e.g. an out-of-edge candidate or report transition)."""


class UniqueViolation(PersistenceError):
    """A UNIQUE / PRIMARY KEY constraint was violated.

    The SQLite backend raises this by converting ``sqlite3.IntegrityError``;
    the in-memory backend raises it from its own uniqueness checks, so both
    backends surface the SAME error type (R10 unique-constraint parity). The
    review-action ``(actor_subject, idempotency_key)`` collision is a special
    case handled as :class:`DuplicateIdempotencyKey` (idempotency semantics),
    not a plain unique violation.
    """