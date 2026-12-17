# Phase 2 Persistence Scope — Tract 6 (persistence layer scaffold)

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Complete (standalone scaffold) |
| Scope | services/persistence/** (new package); parent §4.7 transactional store |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / MUST NOT / SHOULD per RFC 2119 |

## 1. Scope and purpose

A standalone persistence-layer scaffold for the parent §4.7 **transactional**
store: the 9 PostgreSQL tables (candidates, candidate_assertions,
catalog_matches, triage_state, review_actions, reports, report_signoffs,
audit_log, outbox), append-only enforcement, a repository API, and in-memory
+ SQLite implementations with CAS / idempotency / hash-chain / transactional
outbox semantics.

The package is **standalone** in this tract: it does NOT wire into
services/web/bff or services/triage (that is a later tract). The repository
API is designed so a future wiring tract (and a future PostgreSQL backend)
can plug in without redesign.

**Out of scope (explicit):** the ClickHouse `detection_analytics` table
(§4.7) — a separate rebuildable analytics store, "not the decision
authority"; a live PostgreSQL server; pgSphere/PostGIS spatial indexes;
row-level security; PITR; Redis; a Kafka publisher. See D9.

## 2. Design decisions

### D1 — Storage engine for the scaffold: SQLite

The scaffold runs on SQLite (stdlib `sqlite3`) so tests need no live DB
server. The schema is written to be PostgreSQL-compatible via documented
type mappings; the Postgres migration path is deferred to a future tract.

| Parent §4.7 (Postgres) | SQLite scaffold |
| --- | --- |
| `uuid` | `TEXT` |
| `jsonb` | `TEXT` (stores JSON; repository serializes/parses) |
| `timestamptz` | `TEXT` (ISO-8601 UTC) |
| `char(64)` | `TEXT` (SQLite does not pad/length-check; enforced in code where required) |
| `double precision` | `REAL` |
| `integer` / `bigint` | `INTEGER` |
| `boolean` | `INTEGER` (0/1) |
| `bytea` | `BLOB` |
| `GENERATED ALWAYS AS IDENTITY` | `INTEGER PRIMARY KEY AUTOINCREMENT` |

### D2 — Migration mechanism

Numbered SQL files under `services/persistence/migrations/`
(`0001_initial.sql`). `migrations.py` applies unapplied migrations in order,
tracked in a `schema_migrations` table (version, name, applied_at). The
runner is **idempotent** — running twice is a no-op (R1). Each migration
runs in one transaction. The SQL is SQLite-executable; the Postgres-only
bits are documented shims (D3) or deferred (a real Postgres migration is a
future tract).

### D3 — Append-only enforcement

`audit_log` and `review_actions` MUST reject UPDATE and DELETE.

- **Postgres (target):** one trigger per table, `BEFORE UPDATE OR DELETE`,
  sharing the parent's `reject_append_only_mutation()` plpgsql function
  (`RAISE EXCEPTION 'append-only table % cannot be updated or deleted'`).
- **SQLite (scaffold shim):** SQLite trigger syntax does not accept
  `UPDATE OR DELETE` in one trigger and has no plpgsql, so each logical
  trigger becomes TWO physical triggers (`BEFORE UPDATE` + `BEFORE DELETE`),
  each `SELECT RAISE(ABORT, 'append-only table <name> cannot be updated or
  deleted')`. That is 2 logical triggers = 4 physical SQLite triggers. The
  message mirrors the parent pattern. The repository converts the trigger
  abort into `AppendOnlyViolation`. Semantics are portable.

### D4 — Repository API (Python)

Protocol interfaces (so a future Postgres impl can swap in) + methods:

- `CandidateRepository`: `create_candidate`, `get_candidate`,
  `update_candidate_with_cas(candidate_id, expected_entity_version, updates)`,
  `list_candidates` (cursor + sort for the web BFF's needs).
- `CandidateAssertionRepository`: `append_assertion` (immutable; bumps the
  candidate `current_version` + `current_evidence_hash`),
  `get_assertions_by_candidate`.
- `CatalogMatchRepository`: `insert_matches(assertion_id, matches)`,
  `get_matches_by_assertion`.
- `TriageStateRepository`: `get_triage_state`, `upsert_triage_state` (lease
  CAS via `lease_version`).
- `ReviewActionRepository`: `append_review_action` (append-only; returns
  `action_id`; enforces `(actor_subject, idempotency_key)` UNIQUE).
- `ReportRepository`: `create_report`, `get_report`, `update_report_state`
  (§2.9 state-machine validation), `record_signoff`.
- `AuditRepository`: `append_audit` (hash chain), `verify_chain()`.
- `OutboxRepository`: `enqueue(event_id, topic, key, payload)`,
  `list_unpublished()`, `mark_published()`.

### D5 — Repository implementations

- **In-memory** (dict-based): fast tests, no SQLite file; MUST match the
  SQLite impl's observable behavior (same error types on CAS conflict /
  append-only violation / duplicate idempotency key / unique violation).
- **SQLite** (real temp file per test): the authoritative implementation
  (real SQL constraints + triggers).

Parity is verified by `tests/test_in_memory_parity.py` (R10).

### D6 — CAS semantics

`update_candidate_with_cas` requires `expected_entity_version` (the
candidate's `current_version`, kept in step with `triage_state.entity_version`
per parent §2.6). On mismatch it raises `CASConflictError` carrying
`current_version` + `current_state` (so the BFF can return a 409 with the
authoritative values). A matching version succeeds and increments
`current_version`. Racing case: two sequential CAS calls with the same
expected version — the second fails.

Review-action idempotency: `(actor_subject, idempotency_key)` is UNIQUE.
Same key + same body returns the recorded result (idempotent replay, §5.3
Idempotency-Key contract); same key + a DIFFERENT body raises
`DuplicateIdempotencyKey` (a conflict, never a silent overwrite). The same
key under a different actor is allowed (per-actor scope).

### D7 — Evidence hash and audit hash chain

`event_hash = SHA256(previous_event_hash || canonical_event_payload)`
(parent §4.7). `canonical_event_payload` is UTF-8 canonical JSON per
**Appendix B.3**: every finite number serialized with 12 significant decimal
digits (ROUND_HALF_EVEN), negative zero normalized to 0.0, object keys sorted,
strings UTF-8 NFC, array order preserved, NaN/Infinity rejected. The
canonicalizer is reimplemented **self-contained** (stdlib only) in
`persistence/canonical.py`, derived from `services/anomaly`'s `feature_hash.py`
(same B.3 rules) so persistence carries NO cross-service runtime dependency.

`previous_event_hash` = the latest `audit_log` row's `event_hash`; the first
row uses the **empty-string sentinel `""`** (documented). `verify_chain()`
recomputes every hash from the stored rows + checks the linkage; tampering
with any row (payload or hash) is detected.

The hashed payload is the canonical JSON of the event's content fields
(`event_id`, `occurred_at`, `actor_subject`, `action`, `entity_type`,
`entity_id`, `evidence_hash`, `model_versions`, `config_hash`,
`payload_uri`, `payload_sha256`, `merkle_root_id`) — excluding `sequence`
(auto PK), `previous_event_hash` (concatenated separately), and `event_hash`
(the hash itself).

### D8 — Outbox semantics

An outbox row is written **inside the same transaction** as the state
transition (parent §2.9: "Every transition shall be a database transaction
with an outbox row and audit event"). There is NO Kafka publisher in this
tract — the outbox row is the handoff point for a future publisher service.
Atomicity is tested by injecting a failure after the state update and
asserting the whole transaction rolls back (R7).

### D9 — What this tract does NOT do

- No PostgreSQL server run, no live DB connections (SQLite temp files /
  `:memory:` only).
- No wiring into services/web/bff or services/triage (the API is designed to
  be wireable; wiring is a later tract).
- No ClickHouse / `detection_analytics` (separate analytics store).
- No Redis cache, no Kafka publisher, no pgSphere/PostGIS spatial index, no
  row-level security, no PITR (all deferred; the Postgres path per §2.1).

### D10 — Test strategy

pytest, no external services. SQLite temp files per test (`tmp_path`) or
`:memory:`; the in-memory backend covers fast-path behavior parity.
Integration tests cover migration idempotency, CAS, append-only, the audit
hash chain, and outbox transaction atomicity.

## 3. Schema fidelity (parent §4.7)

`migrations/0001_initial.sql` reproduces all 9 §4.7 transactional tables
verbatim (columns, CHECK / UNIQUE / FOREIGN KEY constraints) with the D1
SQLite type mappings, plus the append-only triggers (D3). `detection_analytics`
(ClickHouse) is intentionally NOT created (D9). Every column comes from §4.7;
no column is invented (R11). The `evidence_hash` columns STORE the hash
computed upstream (integration/triage, per §4.5/§4.7) — this tract does not
compute it (R14).

## 4. Boundaries, gaps, and deferred items

- `detection_analytics` (ClickHouse): excluded — separate analytics store.
- `ingested_at_ms` (§4.4): out of scope (R11) — this scaffold covers §4.7's
  transactional tables; exit-review §4 theme 7 notes `ingested_at_ms` has no
  field-level owner (deferred).
- `evidence_hash`: stored as passed (R14), never computed here.
- `candidate_id`: a UUID (parent §4.1); stored as TEXT (D1). Display/string
  ids (e.g. the web mocks' `candidate_1`) are presentation aliases, never keys.
- Deferred to future tracts: PostgreSQL backend + migration, pgSphere spatial
  index, row-level security, PITR, Kafka outbox publisher, Redis cache,
  ClickHouse analytics, BFF/triage wiring.
- Tracked in `services/persistence/TODO.md` (categorized; no invented-field
  workarounds).

## 5. Relationship to frozen docs

This scaffold implements parent §4.7's transactional store and complements
(but does not modify) the frozen docs. `PHASE1_VALIDATION_REPORT.md`,
`PHASE1_EXIT_REVIEW.md`, `PHASE2_*_SCOPE.md`, and the root README are
read-only here. Exit-review §4 field-ownership themes relevant to §4.7
(candidate_id uuid, evidence_hash, ingested_at_ms) are addressed in §4 above.

## 6. Sign-off (manual)

| Field | Value |
| --- | --- |
| Reviewer | __________ |
| Role | __________ |
| Date | __________ |