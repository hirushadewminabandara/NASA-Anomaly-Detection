"""SQLite connection + transaction helpers (PHASE2_PERSISTENCE_SCOPE.md D1/D8).

Connections run in autocommit mode (``isolation_level = None``) so the
:class:`transaction` context manager has explicit control - required for the
transactional-outbox atomicity guarantee (D8/R7): a state transition and its
outbox row commit together or roll back together.

``transaction`` is ambient-aware: if a transaction is already open on the
connection it JOINS it (no nested BEGIN), so a caller can wrap several
repository calls in one atomic unit; otherwise it opens ``BEGIN IMMEDIATE``
(it acquires the write lock up front - SQLite's single-writer model, the
scaffold stand-in for the parent's serializable transactions / SELECT ... FOR
UPDATE, section 4.7).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from persistence.config import PersistenceConfig


def utc_now_iso() -> str:
    """Current UTC time as an ISO-8601 string (timestamptz mapping, D1)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | Path, *, pragmas: dict[str, Any] | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory + the configured pragmas."""
    conn = sqlite3.connect(str(db_path))
    conn.isolation_level = None  # autocommit; transactions are explicit
    conn.row_factory = sqlite3.Row
    for key, value in (pragmas or {}).items():
        if isinstance(value, bool):
            value = int(value)
        # PRAGMA does not bind parameters; values are trusted config scalars.
        conn.execute(f"PRAGMA {key} = {value}")
    return conn


def connect_config(config: PersistenceConfig) -> sqlite3.Connection:
    return connect(config.db_path, pragmas=config.pragmas)


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One atomic unit: commit on success, roll back on any exception.

    Joins an already-open transaction instead of nesting (ambient-aware).
    """
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise