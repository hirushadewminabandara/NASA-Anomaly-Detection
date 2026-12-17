"""Migration runner (PHASE2_PERSISTENCE_SCOPE.md D2).

Numbered SQL files (``NNNN_name.sql``) under the migrations directory are
applied in order, tracked in a ``schema_migrations`` table. The runner is
IDEMPOTENT: an already-applied version is skipped, so running twice is a
no-op (R1).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_version(name: str) -> int:
    """``0001_initial.sql`` -> 1."""
    return int(name.split("_", 1)[0])


def discover(migrations_dir: Path) -> list[tuple[int, str, Path]]:
    """Ordered ``(version, name, path)`` for every ``NNNN_*.sql`` file."""
    files = sorted(Path(migrations_dir).glob("[0-9][0-9][0-9][0-9]_*.sql"))
    return [(_parse_version(f.name), f.name, f) for f in files]


def applied_versions(conn: sqlite3.Connection) -> set[int]:
    conn.execute(_MIGRATIONS_TABLE)
    return {int(row["version"]) for row in conn.execute("SELECT version FROM schema_migrations")}


def apply_migrations(conn: sqlite3.Connection, migrations_dir: Path) -> int:
    """Apply every unapplied migration in order; return the count applied.

    Idempotent: versions already recorded in ``schema_migrations`` are
    skipped, so a second run applies nothing (R1).
    """
    conn.execute(_MIGRATIONS_TABLE)
    applied = applied_versions(conn)
    count = 0
    for version, name, path in discover(migrations_dir):
        if version in applied:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (version, name, _now()),
        )
        count += 1
    return count


def schema_version(conn: sqlite3.Connection) -> int:
    """The highest applied migration version (0 when none)."""
    applied = applied_versions(conn)
    return max(applied) if applied else 0