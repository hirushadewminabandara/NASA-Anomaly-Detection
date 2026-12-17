"""ASTRA persistence layer scaffold (Phase 2 Tract 6, parent section 4.7).

Standalone transactional-store scaffold: the 9 PostgreSQL tables of parent
section 4.7, append-only enforcement, a repository API (candidate, assertion,
catalog-match, triage-state, review-action, report, audit hash-chain,
outbox), and in-memory + SQLite backends with CAS / idempotency / hash-chain /
transactional-outbox semantics.

This package is NOT wired into the web BFF or triage in this tract (that is a
later tract); the API is designed to be wireable. See
PHASE2_PERSISTENCE_SCOPE.md (repo root) for the D1-D10 decision record.
"""

from __future__ import annotations

__version__ = "0.1.0"