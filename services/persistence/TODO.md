# Persistence TODO — deferred items + known gaps (Phase 2 Tract 6)

Everything below is deliberately OUT of this scaffold tract (see
`PHASE2_PERSISTENCE_SCOPE.md` D9 for the decision record). Nothing here
invents a column or a field — the §4.7 schema is verbatim (R11).

## Deferred to a later tract

- **PostgreSQL backend implementation.** The repositories are Protocols with
  SQLite + in-memory implementations. A real Postgres backend (asyncpg/SQLAlchemy,
  `SERIAL`/`GENERATED ALWAYS AS IDENTITY`, `jsonb`, plpgsql append-only
  triggers, `SELECT ... FOR UPDATE`) is the production target; the SQLite
  backend is the scaffold stand-in. Swap-in is a new implementation of the
  same Protocols — no API redesign.
- **ClickHouse `detection_analytics`.** A separate rebuildable analytics
  store (§4.7), NOT the decision authority. Not created here.
- **pgSphere / PostGIS spatial index** on candidate positions (§4.7 Healpix +
  cone search). SQLite has no spatial index; deferred with the Postgres backend.
- **Kafka publisher / outbox consumer.** The outbox row is the handoff point;
  the publisher service that drains `list_unpublished` / `mark_published` is a
  separate tract (§2.9 "every transition shall be a database transaction with
  an outbox row").
- **Wiring into `services/web/bff` and `services/triage`.** This package is
  standalone here; a later tract points the BFF read-side + triage write-side
  at these repositories.
- **Row-level security, PITR, Redis lease/cache.** Production hardening
  items, out of scaffold scope.

## Known gaps (honest, not worked around)

- **`evidence_hash` is stored, never computed (R14).** The persistence layer
  stores the hash it is passed in the `evidence_hash` columns; the hash is
  produced upstream (integration / triage, §4.5/§4.7). A test that needs a
  meaningful hash supplies one; the layer does not derive it.
- **`ingested_at_ms` (§4.4) is out of scope.** This scaffold covers the §4.7
  transactional tables only.
- **SQLite transaction semantics are single-writer.** `BEGIN IMMEDIATE` +
  the ambient-aware `transaction()` is the scaffold stand-in for the parent's
  serializable transactions / `SELECT ... FOR UPDATE`. The outbox atomicity
  guarantee (state update + outbox row commit/roll back together) holds on the
  SQLite backend; a multi-writer Postgres backend will use real row locks.
- **Foreign-key enforcement is SQLite-backend-only** for parity purposes. The
  in-memory backend reproduces CAS / append-only / idempotency / hash-chain /
  unique constraints (the R10 parity surface) but does not emulate FK cascades;
  parity scenarios use referentially valid data.
- **No migration-down / rollback.** Migrations are forward-only and
  idempotent (schema_migrations tracking). A down-migration story is a later
  concern.

## Verified in this tract (not gaps)

- 9 §4.7 tables + append-only triggers migrate idempotently (R1).
- CAS, idempotency, audit hash chain + verify_chain, transactional outbox,
  unique constraints, append-only enforcement, in-memory/SQLite parity (R2-R10).
- CLI `migrate` / `verify-chain` / `--help` (R9).