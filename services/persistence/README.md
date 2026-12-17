# ASTRA Persistence Layer Scaffold (Phase 2 Tract 6)

Standalone persistence-layer scaffold for the parent §4.7 **transactional**
store. It provides the 9 PostgreSQL tables (candidates, candidate_assertions,
catalog_matches, triage_state, review_actions, reports, report_signoffs,
audit_log, outbox) as a SQL migration, a repository API, and in-memory +
SQLite backends with CAS / idempotency / audit-hash-chain / transactional
outbox semantics.

**This package is standalone in this tract.** It is NOT wired into
`services/web/bff` or `services/triage` (a later tract does that); the
repository API is designed so a future wiring tract - and a future PostgreSQL
backend - can plug in without redesign. The full decision record (D1-D10) is
`PHASE2_PERSISTENCE_SCOPE.md` at the repo root.

## Layout

```
pyproject.toml            package + pytest config (uv, pythonpath=src)
config.example.yaml       db path, migration dir, SQLite pragmas (R12: no hardcoded paths)
migrations/
  0001_initial.sql        the 9 §4.7 tables + append-only triggers
src/persistence/
  config.py               typed config loader
  db.py                   SQLite connection + ambient-aware transaction()
  migrations.py           idempotent numbered-migration runner
  models.py               one dataclass per §4.7 table (columns verbatim)
  errors.py               CASConflictError, AppendOnlyViolation,
                          DuplicateIdempotencyKey, InvalidStateTransition, UniqueViolation
  canonical.py            Appendix B.3 canonical JSON + SHA-256 (self-contained)
  in_memory.py            shared dict backend + AppendOnlyDict
  repositories/           one module per repository (Protocol + SQLite + in-memory)
  __main__.py             CLI: migrate, verify-chain
tests/                    pytest suite (no network, no live DB server)
```

## Setup and tests

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+).

```bash
uv sync --extra dev        # install package + pytest
uv run --extra dev pytest -q
```

No external services, no network, no live DB server: every test uses a fresh
SQLite temp file (`tmp_path`) or `:memory:`, or the in-memory backend.

## CLI

```bash
uv run --extra dev python -m persistence migrate --config config.example.yaml
uv run --extra dev python -m persistence verify-chain --config config.example.yaml
uv run --extra dev python -m persistence --help
```

`migrate` is idempotent (running twice applies nothing the second time).
`verify-chain` recomputes the audit_log hash chain and exits 0 (valid) / 1
(tampered).

## Boundaries (what this scaffold does NOT do)

- **`evidence_hash` is stored, never computed** (R14). The hash is produced
  upstream (integration/triage, per §4.5/§4.7); the persistence layer stores
  what it is passed in the `evidence_hash` columns.
- **No ClickHouse `detection_analytics`** - a separate rebuildable analytics
  store, not the decision authority (§4.7); deferred.
- **No live PostgreSQL**, no pgSphere/PostGIS spatial index, no row-level
  security, no PITR, no Redis, no Kafka publisher. The outbox row is the
  handoff point for a future publisher. See PHASE2_PERSISTENCE_SCOPE.md D9.
- **No wiring** into the web BFF or triage (later tract).
- `ingested_at_ms` (§4.4) is out of scope - this scaffold covers §4.7's
  transactional tables.

## Backends and parity

Each repository is a `Protocol` with two implementations: a **SQLite** one
(authoritative - real SQL constraints + append-only triggers) and an
**in-memory** one (dict-based). Both raise the SAME error types on CAS
conflicts, append-only violations, idempotency conflicts, and unique
violations; `tests/test_in_memory_parity.py` runs a representative scenario
against both (R10).