"""Repository interfaces + implementations (PHASE2_PERSISTENCE_SCOPE.md D4/D5).

Each repository is a ``Protocol`` (so a future PostgreSQL backend can swap
in) with two implementations: a SQLite one (authoritative - real SQL
constraints + triggers) and an in-memory one (dict-based, same observable
behavior + error types, R10 parity).
"""

from __future__ import annotations