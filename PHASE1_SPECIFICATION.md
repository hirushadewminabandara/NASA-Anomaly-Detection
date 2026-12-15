# ASTRA Phase 1 Specification

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-14 |
| Status | Phase 1 implementation baseline |
| Primary scope | Roman RAPID replay ingestion through human-confirmed candidate review |
| Human gate | ON by default; OFF requires the Appendix B.2 approval chain and never permits external reporting in Phase 1 |
| Working copy | `E:\AI PROJECT\NASA` |
| Parent architecture | `ASTRA_Implementation_Architecture.md` |
| Build plan | `PHASE1_BUILD_PLAN.md` |
| Normative language | “Shall” denotes a requirement; “should” denotes a strong default; numbers marked `provisional` require calibration before production |

<!-- SECTION_1 -->

# 1. Executive summary

Phase 1 proves the smallest scientifically honest ASTRA path: archived Roman RAPID alerts are replayed offline, validated against the parent normalized-alert contract, processed from supplied cutouts into detections, cross-matched against six authoritative catalog sources, scored by one real/bogus model and one isolation-forest anomaly model, triaged under the parent known-object and human-gate rules, and exposed through a minimal candidate list/detail web UI with confirm/reject actions. Every automated and human decision is written to an append-only PostgreSQL audit hash chain.

Phase 1 proves deterministic replay, coverage-aware evidence, calibrated model outputs, safe known-object closure, review concurrency protection, and a deployable single-namespace path. It does **not** prove live RAPID operation, exoplanet discovery, registry reporting, production MLOps, high-volume stream resilience, or official naming. RAPID remains in `replay` mode because the parent architecture explicitly treats the native RAPID schema as unstable and unsuitable for an unverified production consumer.

The deployment uses PostgreSQL, Kafka, an S3-compatible object store, and a simple checkpointed batch runner in one Kubernetes namespace. Flink, ClickHouse, LakeFS, Argo, MLflow, the model registry, WORM export, SSE, and offline bundles are deferred. This simplification is deliberate: Phase 1 must be reproducible and independently reviewable before distributed orchestration or production observability is added.

The Phase 1 exit is testable: 1,000 archived alerts produce 1,000 schema-valid normalized records with no acknowledged loss; all four poison classes quarantine safely; Roman injection recovery and model/cross-match gates pass their declared evidence; list/detail/confirm/reject work with RBAC, ETags, idempotency and visible feedback; and the astronomer signs the exact artifact hashes.

<!-- SECTION_2 -->

# 2. Phase 1 architecture

## 2.1 Component diagram

```mermaid
flowchart LR
  REPLAY[Configured RAPID replay directory] --> ADAPTER[RAPID replay DataSource adapter]
  ADAPTER --> RAW[S3-compatible immutable raw store]
  ADAPTER --> NORM[Normalization and deterministic IDs]
  NORM --> KAFKA[Kafka normalized alerts]
  KAFKA --> BATCH[Simple checkpointed batch runner]
  BATCH --> FITS[Validated cutout reader]
  FITS --> EXTRACT[PSF and segmentation extraction]
  EXTRACT --> XMATCH[Bayesian catalog cross-match]
  XMATCH --> MODELS[Real bogus and isolation forest]
  MODELS --> TRIAGE[Triage policy]
  TRIAGE --> PG[(PostgreSQL candidates and review)]
  TRIAGE --> AUDIT[Append-only audit hash chain]
  PG --> API[FastAPI candidate and review APIs]
  API --> BFF[Fastify BFF OIDC RBAC]
  BFF --> UI[Next.js candidate list detail and actions]
  XMATCH --> CATALOGS[Gaia 2MASS AllWISE NED SIMBAD MPC]
  ADAPTER --> QUAR[Sanitized JSONL quarantine]
```

## 2.2 Data-flow diagram

```mermaid
flowchart TD
  A[Replay file] --> B[Read bytes and calculate payload SHA-256]
  B --> C{Valid JSON and known synthetic schema?}
  C -->|No| Q[Quarantine reason without crash]
  C -->|Yes| D[Extract parent normalized fields]
  D --> E{Schema validation passes?}
  E -->|No| Q
  E -->|Yes| F[Persist raw product and products manifest]
  F --> G[Generate deterministic IDs and idempotency key]
  G --> H[Normalized alert topic]
  H --> I[Batch runner stage]
  I --> J[Validate difference cutouts and WCS]
  J --> K[PSF and segmentation measurements]
  K --> L[Detection Avro and Parquet]
  L --> M[Coverage-aware six-catalog queries]
  M --> N{All required evidence terminal?}
  N -->|No and retry cap not reached| O[Retry dependency]
  N -->|No and cap reached| P[EVIDENCE_STALE]
  N -->|Yes| R[Real bogus and anomaly scores]
  R --> S{Known posterior at least 0.995?}
  S -->|Yes| T[AUTO_CLOSED_KNOWN]
  S -->|No| U{Gate ON?}
  U -->|Yes| V[PENDING_REVIEW]
  U -->|No| W[AUTO_CONFIRMED_UNIDENTIFIED]
  V --> X[Reviewer confirm or reject]
  X --> Y[Review action and audit event]
  W --> Y
```

## 2.3 Deployment diagram

```mermaid
flowchart TB
  USER[Reviewer browser] --> INGRESS[TLS ingress]
  INGRESS --> BFFPOD[BFF pod]
  BFFPOD --> APIPOD[API pods]
  APIPOD --> PGHA[(PostgreSQL primary)]
  APIPOD --> S3[(S3-compatible object store)]
  ADAPTERPOD[Replay adapter pod] --> S3
  ADAPTERPOD --> KAFKAPOD[(Kafka and Schema Registry)]
  BATCHPOD[Batch runner pods] --> KAFKAPOD
  BATCHPOD --> S3
  BATCHPOD --> PGHA
  UIPOD[Next.js UI pod] --> INGRESS
```

Phase 1 uses one Kubernetes namespace and does not deploy Flink, ClickHouse, LakeFS, Argo, MLflow, Redis, a model registry, or an SSE gateway. Stateful services are basic single-instance deployments for development and pilot evidence; production HA remains deferred to the parent architecture.

<!-- SECTION_3 -->

# 3. Phase 1 module specifications

Only the following parent modules are implemented. Contracts not repeated here are unchanged from parent §3.

| Module | Phase 1 responsibility and interface changes | Inputs and outputs | Key algorithms and failure modes |
|---|---|---|---|
| RAPID replay adapter | Implements parent §3.1 `DataSource` in `replay` mode only. `discover` lists the configured replay directory; `fetch` yields `RawProduct`; no live Kafka consumer or URL is used | Inputs: JSON/JSONL archive files, config, schema fingerprint. Outputs: raw bytes, normalized Avro record, quarantine record, checkpoint | Deterministic UUIDv5 detection ID and idempotency key from source/product/normalization versions. Malformed JSON, unknown schema, missing product and missing required field quarantine without crash |
| Raw/object-store client | Persists raw payload and product references before downstream processing | Inputs: `RawProduct` and products list. Outputs: immutable version ID and SHA-256 manifest | Duplicate content is idempotent. Write failure blocks acknowledgement; no zero-filled substitute is permitted |
| FITS/cutout reader | Reads science/reference/difference cutouts supplied by replay alerts; does not re-difference images | Inputs: product URIs, masks, variance, WCS. Outputs: validated pixel arrays and metadata | Header/shape/WCS/unit validation. Corrupt, missing or oversized products mark evidence incomplete |
| Source extraction | Point and extended extraction only; no light-curve transformer or sky viewer | Inputs: cutouts, variance, masks, WCS. Outputs: parent detection records and Parquet | PSF and segmentation methods from parent §3.4–3.5; blends and negative residuals remain distinct |
| Injection generator | Roman simulation point/extended/trail injections for validation | Inputs: seeded simulation and truth manifest. Outputs: injected cutouts and truth table | Reproducible seeds. Final recovery uses a truth set not used for threshold tuning |
| Catalog adapters | Gaia DR4, 2MASS, AllWISE, NED, SIMBAD, MPC only | Inputs: position/covariance/epoch, snapshots, coverage. Outputs: terminal evidence states and match candidates | Recorded fixtures are authoritative in tests. Gaia epoch propagation and tier rules unchanged from parent §3.7 |
| Bayesian cross-match | Implements parent §3.7 likelihood-ratio model and tier thresholds | Inputs: candidate evidence and all six catalog results. Outputs: identity/host/mover posterior and coverage state | Aggregators do not add independent likelihood. Query failure blocks eligibility |
| Real/bogus model | One versioned model, not the parent five-member ensemble | Inputs: six-channel cutouts and metadata. Outputs: `real_probability`, artifact score, model hash | Calibration and confusion/PR outputs are mandatory. Model cannot override evidence-completeness rules |
| Anomaly model | One isolation forest, 500 trees, 128 engineered features; architecture unchanged from parent §6.2 | Inputs: engineered detection features. Outputs: ranking-only anomaly score and feature hash | Fixed seed/version. No probability semantics and no catalog-match labels as truth |
| Triage | Parent priority and closure policy with Appendix B state fixes | Inputs: scores, posteriors, evidence states, config version. Outputs: `AUTO_CLOSED_KNOWN`, `PENDING_REVIEW`, `AUTO_CONFIRMED_UNIDENTIFIED`, `EVIDENCE_STALE`, artifact closure | `known_posterior>=0.995` is the only known auto-close rule. Everything else eligible escalates when the gate is ON |
| PostgreSQL persistence | Parent candidate/assertion/match/triage/review/outbox subset | Inputs: assertions and review actions. Outputs: committed candidate and review state | Transactions plus explicit entity version. No ClickHouse analytics |
| Audit | Append-only parent hash chain; WORM and daily signed roots deferred | Inputs: canonical decisions. Outputs: audit row and event hash | Audit failure aborts the decision commit |
| Candidate/review API | Only list/detail/confirm/reject endpoints from parent §5.3 | Inputs: authenticated requests and ETags. Outputs: candidate pages, detail, action results | RBAC, CSRF, idempotency and stale-version protection are mandatory |
| BFF and UI | Candidate list/detail and confirm/reject only | Inputs: OIDC session and API responses. Outputs: accessible web screens and visible action feedback | No SSE, review queue, saved searches, bulk actions, reports, admin console or sky viewer |
| Batch runner | Replaces Argo/Flink orchestration for Phase 1 | Inputs: normalized records and stage configs. Outputs: persisted stage checkpoints | Kill/restart resumes idempotently; stage retries are bounded |
| Kafka publisher | Publishes normalized Avro records only; no live consumer | Inputs: normalized records and checkpoint. Outputs: `astra.alert.normalized.v1` messages | Broker failure retains checkpoint; retry cannot create duplicate committed effects |

Deferred modules remain forbidden in Phase 1: exoplanet/MAST/Lightkurve, Solar-system discovery beyond MPC rejection, reporting/naming, registry submission, MLflow/model registry, feature store, SSE, offline bundles, review queue UI and administration screens.

<!-- SECTION_4 -->

# 4. Phase 1 data schemas

## 4.1 Avro and Parquet subset

- `astra.alert.normalized.v1.avsc` is copied verbatim from parent §4.2 into the replay adapter package. No field may be added, renamed or defaulted without a parent-architecture change. The extracted schema file is SHA-256 hashed and the hash is recorded in the replay contract.
- `astra.detection.v1.avsc` and the `astra_detection_v1` Parquet message are unchanged from parent §4.3–4.4. Phase 1 writes only detections from supplied RAPID cutouts.
- `astra.ingest.raw.v1`, `astra.alert.normalized.v1`, `astra.detection.created.v1`, `astra.crossmatch.completed.v1`, `astra.anomaly.scored.v1`, `astra.triage.state.changed.v1`, `astra.review.decided.v1` and `astra.audit.event.v1` are the only event topics used. Parent §5.4 topic names, keys, ordering and envelope requirements remain unchanged.

## 4.2 New evidence-state fields

The following additions are required by open issue 1 and are scoped to candidate assertions/triage state:

```json
{
  "evidence_retry_count": 0,
  "evidence_last_attempt_at": "2026-12-14T10:00:00Z",
  "evidence_stale_reason": null,
  "evidence_state": "COMPLETE"
}
```

- `evidence_state` enum: `COMPLETE`, `IN_PROGRESS`, `RETRYING`, `QUERY_FAILED`, `INCOMPLETE_EVIDENCE`, `EVIDENCE_STALE`.
- `EVIDENCE_STALE` is terminal for automatic processing. An operator may explicitly request a new enrichment attempt; that request creates a new assertion version and does not mutate the stale event.
- Automatic enrichment retry cap: **3 attempts `provisional`**. Maximum age before stale without successful terminal evidence: **24 hours `provisional`**.
- A stale candidate can never satisfy unidentified eligibility, known auto-close or an autonomous gate transition.

## 4.3 PostgreSQL subset

Phase 1 uses parent §4.7 tables `candidates`, `candidate_assertions`, `catalog_matches`, `triage_state`, `review_actions`, `outbox`, and `audit_log`, with the additions above. `reports`, `report_signoffs`, `transit_candidates`, ClickHouse tables and WORM export are not created.

Required Phase 1 constraints are unchanged: candidate coordinates and probability ranges, unique candidate/version/evidence hash, append-only review and audit triggers, and outbox publication state. `triage_state.evidence_state` is added and constrained to the enum in §4.2.

<!-- SECTION_5 -->

# 5. Phase 1 API specifications

Transport, OIDC, CSRF, cursor, ETag, idempotency and Problem+JSON rules are unchanged from parent §5.1. Only three endpoints are implemented:

| Endpoint | Method and role | Phase 1 contract |
|---|---|---|
| `/api/v1/candidates` | GET, `reader`, `operator`, `reviewer`, `pi_admin` | Supports only `status`, `survey`, `match_tier`, `min_score`, `from`, `to`, `sort`, `after`, `limit`. Stable order `priority DESC, candidate_id ASC`. Default limit 50, maximum 200. P95 <1 s at the Phase 1 benchmark |
| `/api/v1/candidates/{candidateId}` | GET, all Phase 1 roles | Returns current candidate, `ETag`, assertion version, evidence state/hash, matches, scores, cutout references and provenance. Returns 404 for missing ID |
| `/api/v1/candidates/{candidateId}/review-actions` | POST, `reviewer` or `pi_admin` | Accepts only `CONFIRM_UNIDENTIFIED` and `REJECT`. Requires rationale, `entity_version`, current `evidence_hash`, `Idempotency-Key`, `If-Match` and CSRF token. 201 on commit; 403 for wrong role; 409 for stale version/evidence or idempotency conflict |

`ReviewActionRequest` and `ReviewActionResult` remain unchanged from parent §5.3, except Phase 1 rejects `RECLASSIFY` and `REQUEST_FOLLOWUP` with `422 PHASE1_UNSUPPORTED_ACTION`. No lease endpoint is implemented: the UI uses the entity ETag and idempotency key to prevent lost updates; long review leases remain deferred.

OpenAPI 3.1 must validate in CI. The UI may call only these three BFF routes; all domain services remain cluster-internal.

<!-- SECTION_6 -->

# 6. Phase 1 validation plan

Phase 1 applies parent §8.1–8.4 to the scoped system. Exit criteria are concrete and must be captured in machine-readable evidence.

| Validation | Required Phase 1 pass/fail evidence |
|---|---|
| Replay ingestion | 1,000 valid archived alerts yield exactly 1,000 schema-valid normalized records, zero acknowledged raw loss, and deterministic duplicate suppression. Malformed JSON, unknown schema, missing product and missing required field each quarantine with a sanitized reason and no process crash |
| Injection recovery | Declared clean Roman-simulation S/N ≥10 cells achieve recall ≥0.95 and a 95% lower confidence bound ≥0.90. All weaker required cells publish measured efficiency and confidence intervals; underpowered slices are marked `INSUFFICIENT_EVIDENCE`, never silently passed |
| Real/bogus model | At the selected operating threshold, precision ≥0.98 on eligible validation slices, ECE ≤0.03, and confusion/PR/calibration artifacts are attached. Model and feature hashes are frozen before evaluation |
| Anomaly model | Fixed-seed scores reproduce exactly on replay; leakage checks pass; report includes rank metrics only. The model is not evaluated as a known-object or discovery probability |
| Cross-match truth set | All six required sources have terminal evidence states for every scored candidate. Zero false known closures occur in the Phase 1 truth set. Boundary tests cover 0.10, 0.90 and 0.995; Gaia epoch, coverage, correlated evidence, host/context and MPC cases match expected dispositions |
| Candidate policy | State-table tests cover known auto-close, artifact closure, retrying, stale transition, gate ON and gate OFF. `EVIDENCE_STALE` and incomplete evidence cannot be confirmed or auto-labeled unidentified |
| API and UI | List/detail/confirm/reject Playwright tests pass on Chromium, Firefox and WebKit; keyboard-only and 200% zoom work; axe reports no critical or serious violation. API tests cover RBAC, cursor stability, ETag, idempotency, CSRF and 409 responses |
| Persistence and audit | Audit hash-chain verifier passes; UPDATE/DELETE raises; simulated audit write failure rolls back the decision. Backup/restore preserves candidates and audit chain |
| Deployment | One namespace passes readiness checks; a killed batch stage restarts from checkpoint without duplicate committed effects; 401/403 and stale-evidence paging drill pages within 60 seconds `provisional` |

Science validation follows parent §8.5 but is compressed to Phase 1: pre-registered fixtures/truth sets, blind astronomer review of a stratified sample, no schedule-based waiver, and a signed exit package referencing exact data/model/config/code hashes.

<!-- SECTION_7 -->

# 7. Phase 1 web UI specification

Roles are unchanged from parent §11.1: `operator`, `reviewer`, `pi_admin`, and `reader`. Authorization is enforced by the BFF and again by the API.

| Route and components | Phase 1 behavior |
|---|---|
| `/candidates`: `CandidateFilterBar`, `CandidateTable`, `PaginationControls` | Displays designation, position, priority, anomaly score, real probability, maximum match tier, evidence state, survey and status. Supports only Phase 1 filters and cursor pagination. API errors show a rose banner; loading uses an indigo spinner; no silent empty success |
| `/candidates/[candidateId]`: `CutoutTriplet`, `LightCurveChart`, `CatalogMatchTable`, `ScoreExplanation`, `ProvenanceTimeline`, `ReviewActionBar` | Shows current ETag/evidence state before actions. Cutouts use shared stretch/mask controls. Every displayed value resolves to its product, catalog query, model version and audit link. `EVIDENCE_STALE` disables confirm and shows an amber explanation |
| Confirm/reject dialogs in `ReviewActionBar` | Require rationale of 10–10,000 characters and current entity version. Buttons show an internal spinner. Committed action shows emerald success with audit cursor; 409 shows rose error plus current evidence for re-review; duplicate click creates one action |

No dashboard, review queue, saved searches, bulk actions, sky viewer, report editor, catalog explorer, audit viewer, admin console, naming tool or SSE live update is implemented. The UI does not optimistically display a final review state; it waits for the committed API response.

<!-- SECTION_8 -->

# 8. Assumptions and open questions

## 8.1 Assumptions

1. Archived RAPID replay files are supplied locally in a stable file order; no live endpoint, credentials or quota are used.
2. The synthetic replay native contract is named `rapid-replay-synthetic-v1` and is explicitly not the real RAPID schema.
3. The parent §4.2 inline Avro schema is extracted verbatim; any apparent field gap is recorded in `TODO.md` and blocks that field rather than being guessed.
4. Catalog adapters are tested against recorded immutable fixtures and snapshot manifests; no unbounded live query is part of CI.
5. One approved real/bogus artifact and one trained isolation-forest artifact are supplied before M3 model integration.
6. A test OIDC issuer and role fixtures are supplied for M4; production identity configuration is not required.
7. A single Kubernetes namespace with basic Postgres, S3-compatible storage and Kafka is available for M5.
8. The astronomer reviewer is available at milestone gates and has authority to block exit.

## 8.2 Open questions

| Question | Consequence if unresolved |
|---|---|
| What are the real archived RAPID native field names and schema fingerprints? | Live RAPID remains disabled; replay-only synthetic mapping stays in force |
| Which exact catalog snapshot manifests form the signed truth baseline? | M3 cross-match implementation and M6 truth validation are blocked |
| Which real/bogus artifact, split and calibration population are approved? | M3 model integration and M6 evaluation are blocked |
| Which OIDC test issuer and role fixtures are supplied? | M4 BFF/UI integration cannot pass authorization tests |
| Which cluster, S3 endpoint and Kafka endpoints are supplied for M5? | Deployment and end-to-end gates are blocked |
| What are the frozen centroid/photometry/model tolerances? | Injection and model validation cannot be unblinded |
| Who receives 401/403 and stale-evidence pages, and through which channel? | Paging drill cannot close; runbook remains provisional |

<!-- APPENDIX_A -->

# Appendix A — Delta from parent

| Area | Phase 1 decision | Reason | Parent reference |
|---|---|---|---|
| Survey ingestion | Roman RAPID replay only | Native RAPID schema unstable; replay is deterministic and does not require provider credentials | §3.1–3.2 |
| Image processing | Use RAPID-supplied science/reference/difference cutouts; validate but do not rebuild differences | Avoids a full reference pipeline while still exercising extraction and provenance | §3.4–3.5 |
| Catalogs | Gaia DR4, 2MASS, AllWISE, NED, SIMBAD, MPC | Covers identity, IR context, extragalactic context and mandatory mover rejection with the smallest calibrated set | §3.2, §3.7 |
| Models | One real/bogus model and one isolation forest | Proves scoring/provenance/calibration without a production ensemble or registry | §6.1–6.6 |
| Provisional classifier | Not implemented | A single anomaly/real model cannot support a meaningful hierarchical class taxonomy | §6.2 |
| Triage | Parent policy with explicit stale and gate-OFF states | Closes the seven open issues while preserving parent thresholds | §3.6–3.7 |
| Review | List/detail/confirm/reject only | Minimal safe human gate; queue/leases/comments/follow-up are unnecessary for the Phase 1 proof | §5.2, §11.2 |
| Audit | PostgreSQL append-only hash chain; WORM/Merkle export deferred | Local transactional integrity is required first; permanent archive needs retention policy and KMS | §4.7, §12.3 |
| Persistence | PostgreSQL only; no ClickHouse | Phase 1 volume does not require analytical distributed storage | §2.1 |
| Orchestration | Simple checkpointed batch runner; no Flink/Argo | Smaller reproducible pilot; parent orchestration returns in Phase 2+ | §3.4 |
| Data versioning | Local content-addressed manifests; no LakeFS/DVC/Feast | No external data platform dependency before science contracts stabilize | §7.1 |
| MLOps | Versioned artifacts and frozen evaluation evidence; no MLflow registry/shadow/canary | One model and one validation set do not need a registry lifecycle yet | §7.1–7.2 |
| Web UI | No SSE/dashboard/admin/sky/report screens | Phase 1 UI only needs safe candidate review | §11.2–11.5 |
| Exoplanets | Entire track deferred | Out of Phase 1 scope; per-transit S/N floor remains a Phase 2 prerequisite | §3.8, §6.7 |
| External reporting | Disabled | No official naming or irreversible side effects during pilot | §9 |

<!-- APPENDIX_B -->

# Appendix B — Resolution of the 7 open issues

## B.1 `INCOMPLETE_EVIDENCE` has no terminal state

Automatic enrichment is bounded to **3 attempts `provisional`** and **24 hours `provisional`**. `QUERY_FAILED` or `INCOMPLETE_EVIDENCE` transitions to `EVIDENCE_STALE` when either cap is reached. `EVIDENCE_STALE` is terminal for automation, is shown in the UI, and cannot be used as novelty evidence. An operator can explicitly request re-enrichment; this creates a new assertion version and an audit event rather than rewriting the stale assertion. This modifies parent §2.9 and §3.3 and adds the fields in Phase 1 §4.2.

## B.2 Human-gate-OFF policy is under-specified

Gate OFF is a configuration state, not an absence of control. It requires two independent `pi_admin` approvals, a written reason, and an audit event recording the configuration version and both approvers. With gate OFF, an otherwise eligible candidate may become `AUTO_CONFIRMED_UNIDENTIFIED`; incomplete, stale, artifact or nonterminal-evidence candidates cannot. Gate OFF never permits external reporting, naming, registry submission, or a public discovery claim in Phase 1. This modifies parent §2.9, §9.3 and §12.1.

## B.3 Evidence hash versus floating-point nondeterminism

Before hashing, every finite number is serialized with **12 significant decimal digits `provisional`**, rounded half-even; negative zero is normalized to zero. Object keys are sorted, strings use UTF-8 NFC, array order is preserved, and NaN/Infinity are invalid inputs. The canonical payload, schema version, code/config version and numeric rule version are hashed together. Bitwise identical science values are not claimed; Phase 1 evidence hashes are reproducible under this declared rule. This modifies parent §2.1, §4.1 and §4.7.

## B.4 Exoplanet unidentified lacks a per-transit S/N floor

This issue is **explicitly deferred to Phase 2**. Phase 1 contains no exoplanet module or schema, so no floor is invented here. Phase 2 must define and validate a per-transit S/N floor before the exoplanet path can be enabled. Until then, exoplanet candidate eligibility is blocked by this open issue. This modifies parent §3.8 and §6.7 as a deferred prerequisite.

## B.5 Probable-tier thresholds are not cross-referenced

The authoritative tier thresholds are those in parent §3.7 and apply everywhere, including any future §3.8 use: Confirmed `P_identity>=0.995`; Probable `0.90<=P_identity<0.995`; Ambiguous `0.10<=P_identity<0.90`; No-match `P_identity<0.10`. Auto-close requires the parent global known-posterior threshold `0.995`. No separate exoplanet or module-local tier may redefine these boundaries. Boundary tests at 0.10, 0.90 and 0.995 are mandatory.

## B.6 Priority weights lack an “initial value pending calibration” caveat

All parent §3.6 weights and P0–P3 boundaries are **`provisional` initial values**. They must not be interpreted as calibrated probabilities or production-optimal policy. Configuration validates that the six weights sum to 1.0 within 1e-9 and records the policy/calibration owner. Any change requires an astronomer-approved validation run and a new policy version. This modifies parent §3.6 and §6.1.

## B.7 401/403 retry behavior lacks operator paging

A 401 or 403 immediately stops the affected credential/source scope; it is never retried with the same credential. The adapter retains its checkpoint and emits a critical page within **60 seconds `provisional`**, deduplicated by `source_id + credential_scope + status`, including runbook and operator links. Work resumes only after an operator confirms credential remediation. This modifies parent §3.3 and §7.4.
