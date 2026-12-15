# ASTRA Phase 1 Build Plan

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-14 |
| Status | Ready for Phase A specification |
| Working copy | `E:\AI PROJECT\NASA` |
| Parent architecture | `ASTRA_Implementation_Architecture.md` |
| Team assumption | 2–3 engineers plus 1 astronomer reviewer |
| Ticket count | 54 |
| Total estimated effort | 105 person-days |
| Longest dependency chain | 52 person-days |

## 1. Critical path summary

The critical path runs from evidence-hash canonicalization and the frozen replay contract through replay ingestion, FITS/cutout processing, source extraction and injections, real/bogus and anomaly inference, triage, Postgres/audit, protected review actions, UI, end-to-end deployment, and final science exit review. Other adapters, catalog integrations, and validation work can proceed in parallel once their contract dependencies are satisfied. The longest chain is **52 person-days**; total ticket effort is **105 person-days**, so a three-engineer team can parallelize implementation but cannot compress the dependency chain below 52 person-days without changing scope or acceptance gates.

```mermaid
flowchart LR
  A[P1-001 Baseline 1d] --> B[P1-004 Hash rule 1d]
  B --> C[P1-009 Replay contract 2d]
  C --> D[P1-011 Reader quarantine 2d]
  D --> E[P1-016 CLI replay 2d]
  E --> F[P1-018 S3 manifests 2d]
  F --> G[P1-019 FITS reader 2d]
  G --> H[P1-020 Difference validation 2d]
  H --> I[P1-021 Extraction 3d]
  I --> J[P1-023 Injections 3d]
  J --> K[P1-024 Science tests 2d]
  K --> L[P1-032 Real bogus 4d]
  L --> M[P1-033 Isolation forest 3d]
  M --> N[P1-034 Triage 2d]
  N --> O[P1-035 Postgres 2d]
  O --> P[P1-036 Audit 2d]
  P --> Q[P1-038 Review API 3d]
  Q --> R[P1-039 BFF auth 3d]
  R --> S[P1-040 List UI 3d]
  S --> T[P1-042 Review UI 2d]
  T --> U[P1-046 End to end 3d]
  U --> V[P1-050 Recovery validation 2d]
  V --> W[P1-054 Exit approval 1d]
```

## 2. Milestones

| Milestone | Goal | Entry criteria | Exit criteria |
|---|---|---|---|
| M0: Pre-work and open issues | Freeze contracts and resolve all seven issues | Parent architecture read; Phase 1 scope confirmed | Seven issues have written rules; replay schema/fixtures and acceptance domains are versioned; P1-001 through P1-009 pass |
| M1: RAPID replay adapter | Prove deterministic, resilient offline ingestion | M0 exit | 1,000 archived alerts produce 1,000 schema-valid normalized records; malformed/unknown/missing products quarantine; fresh-venv tests and CLI pass |
| M2: Image science | Process supplied cutouts into detections and injections | M1 exit; S3 test bucket available | Valid FITS products yield schema-valid detections and Parquet; missing/corrupt products fail closed; injection fixtures reproduce golden results |
| M3: Evidence, models, and triage | Produce calibrated match evidence, scores, and policy states | M2 exit; catalog snapshots/truth set available | Gaia/2MASS/AllWISE/NED/SIMBAD/MPC results include coverage; tier/posterior tests pass; model and policy metrics meet declared fixtures |
| M4: Persistence, API, audit, and UI | Permit safe list/detail/confirm/reject workflows | M3 exit; Postgres and OIDC test configuration ready | Candidate APIs enforce cursor/ETag/idempotency/RBAC; audit chain is append-only; two UI routes work with visible action feedback |
| M5: Deployment and integration | Run the Phase 1 path in one namespace | M4 exit; Kubernetes/S3/Kafka test environment ready | Postgres, S3, Kafka, batch runner, APIs and UI deploy; replay-to-review path passes; paging and restore drills pass |
| M6: Phase 1 exit | Demonstrate science and operational acceptance | M5 exit; frozen validation set and reviewer available | Replay, injection-recovery, model, cross-match, E2E and accessibility evidence passes; astronomer signs the exact artifacts |

## 3. Ticket table

Estimates are person-days. Dependencies refer to ticket IDs. Every acceptance check must be captured in a test log, fixture manifest, or signed review record.

| id | title | milestone | dependencies | estimate | acceptance criteria | parent-doc reference |
|---|---|---|---|---:|---|---|
| P1-001 | Architecture baseline and Phase 1 kickoff | M0 | none | 1 | Scope map lists every in-scope/deferred item, seven issues, M0–M6 owners and open blockers; reviewer signs the map with no Phase 2 module silently enabled | §2, §3, §10 |
| P1-002 | Resolve evidence retry cap and `EVIDENCE_STALE` | M0 | P1-001 | 1 | Specification defines bounded retry, stale transition, terminal behavior and operator retry; unit cases cover recovery before cap, cap reached, and new evidence after stale | §2.9, §3.3, §3.7 |
| P1-003 | Resolve human-gate-OFF policy | M0 | P1-001 | 1 | Specification states approvals, eligible autonomous transition, prohibited states, audit fields and Phase 1 reporting ban; policy tests cover ON/OFF and incomplete evidence | §2.9, §11.1, §12.1 |
| P1-004 | Resolve evidence-hash float canonicalization | M0 | P1-001 | 1 | Canonicalization defines key order, Unicode, number precision/rounding, signed zero and non-finite rejection; golden hashes pass on two independent runs and NaN fails | §2.1, §4.1, §4.7 |
| P1-005 | Resolve exoplanet S/N floor deferral | M0 | P1-001 | 0.5 | Appendix decision explicitly defers a per-transit floor to Phase 2 and blocks exoplanet activation until defined; Phase 1 dependency scan contains no exoplanet module | §3.8, §6.7 |
| P1-006 | Cross-reference Probable-tier thresholds | M0 | P1-001 | 0.5 | Specification states the §3.7 Confirmed/Probable/Ambiguous/No-match ranges once and references them from §3.8; boundary tests cover 0.10, 0.90 and 0.995 | §3.7, §3.8 |
| P1-007 | Tag priority weights as provisional | M0 | P1-001 | 0.5 | Every weight and P0–P3 boundary is marked `provisional`; configuration rejects a weight sum outside 1.0±1e-9 and documents calibration ownership | §3.6, §6.1 |
| P1-008 | Add 401/403 operator paging rule | M0 | P1-001 | 0.5 | Specification requires immediate scope stop, critical page, checkpoint retention and runbook link; simulated 401 and 403 each emit one deduplicated page within 60 seconds | §3.3, §7.4 |
| P1-009 | Pin replay schema and synthetic fixture contract | M0 | P1-001, P1-004 | 2 | Parent §4.2 is extracted verbatim to `astra.alert.normalized.v1.avsc`; valid, malformed JSON, unknown-version and missing-product fixtures are versioned; native RAPID mapping gaps are listed rather than guessed | §3.1, §4.1–4.2 |
| P1-010 | Create replay adapter package and configuration | M1 | P1-009 | 1 | Fresh Python 3.11+ venv installs the package; YAML controls all paths/versions; `--help` exits 0 without services or hardcoded URLs | §3.1–3.3 |
| P1-011 | Implement replay reader and poison quarantine | M1 | P1-009 | 2 | Reader processes JSON/JSONL files in stable order; malformed JSON, unknown fingerprint and missing product append sanitized JSONL reasons and do not raise | §3.1–3.3 |
| P1-012 | Implement Avro loader and validator | M1 | P1-009 | 2 | Valid fixture passes `fastavro` validation; missing field, bad UUID and bad enum each fail with field path; loader rejects a modified schema fingerprint | §4.2 |
| P1-013 | Implement normalization and deterministic IDs | M1 | P1-009, P1-004 | 2 | Two runs over identical bytes/config produce identical `detection_id` and `idempotency_key`; changed normalization version changes both; emitted records validate against §4.2 | §4.1–4.2 |
| P1-014 | Implement atomic checkpoint restore | M1 | P1-009 | 1 | Save/restore returns identical filename and record offset; interrupted temp write leaves the previous checkpoint intact; resume skips already committed offsets | §3.1, §3.3 |
| P1-015 | Implement retry decorator and paging hook | M1 | P1-008, P1-009 | 1 | Mock failing twice then succeeding returns value after three attempts; full-jitter delay stays within bounds; `Retry-After` overrides backoff; 401/403 pages without retry | §3.3 |
| P1-016 | Integrate CLI and 1,000-alert replay | M1 | P1-010, P1-011, P1-012, P1-013, P1-014, P1-015 | 2 | CLI ingests 1,000 valid archived alerts, emits exactly 1,000 schema-valid `normalized.alert.v1` records, and writes counts for malformed JSON, unknown schema, missing product and missing required field without external services | §3.1–3.3, §5.4 |
| P1-017 | Verify adapter in fresh venv and document | M1 | P1-016 | 1 | Fresh install, pytest, `--help`, and fixture replay commands pass verbatim from README; test run needs no Kafka/Postgres/network and reports deterministic counts | §3.1–3.3 |
| P1-018 | Implement S3 raw and cutout manifests | M2 | P1-016 | 2 | Raw payload and every cutout are persisted before processing with SHA-256/version IDs; duplicate write is idempotent; simulated write failure blocks acknowledgement | §2.5, §3.1, §12.3 |
| P1-019 | Implement validated FITS cutout reader | M2 | P1-018 | 2 | Valid science/reference/difference FITS files load with WCS/unit metadata; corrupt headers, oversized arrays and missing products fail closed with sanitized errors | §3.4–3.5, §12.3 |
| P1-020 | Validate RAPID difference products | M2 | P1-019 | 2 | Pipeline verifies `science_minus_reference`, mask/variance presence, shape/WCS alignment and product hashes; invalid sign or missing variance marks evidence incomplete without inventing re-differencing | §3.4–3.5 |
| P1-021 | Implement PSF and segmentation extraction | M2 | P1-020 | 3 | Golden cutouts recover injected point and extended sources with measured centroid/photometry tolerances; negative residual, blend and masked-edge cases remain distinct | §3.4–3.5 |
| P1-022 | Emit detection Avro and Parquet | M2 | P1-004, P1-021 | 2 | Every extracted source validates against `astra.detection.v1.avsc`; Parquet roundtrip preserves nulls, upper limits, covariance and provenance; non-finite evidence hash input is rejected | §4.3–4.4 |
| P1-023 | Build Roman simulation injection generator | M2 | P1-021 | 3 | Generator injects point/extended/trail sources across declared S/N, detector-edge and host-gradient cells; seed and truth manifest reproduce identical pixels on two runs | §6.3, §8.2 |
| P1-024 | Add science golden and unit tests | M2 | P1-022, P1-023 | 2 | Golden tests cover WCS, units, PSF/segmentation, negative residuals, masks and non-finite values; all pass without live archives and record numeric tolerances | §3.5, §8.1 |
| P1-025 | Define catalog snapshots and coverage model | M3 | P1-016 | 2 | Six source configurations pin release/snapshot, endpoint, local quota and coverage fields; tests distinguish empty-in-coverage, outside-footprint, stale and query failure | §3.2, §3.7 |
| P1-026 | Implement Gaia DR4 epoch-aware adapter | M3 | P1-025 | 3 | Recorded DR4 fixtures verify `ref_epoch`, pmRA convention, covariance propagation and release-qualified IDs; missing proper motion is not converted to zero | §3.2, §3.7 |
| P1-027 | Implement 2MASS and AllWISE adapters | M3 | P1-025 | 2 | Recorded fixtures apply 2.5/4.0 arcsec retrieval defaults, local coverage and native photometry; timeout returns `QUERY_FAILED`, never no-match | §3.2, §3.7 |
| P1-028 | Implement NED and SIMBAD adapters | M3 | P1-025 | 2 | Fixtures preserve host/context versus identity, morphology/size, aliases and snapshot age; NED calls remain single-concurrency at ≤1 request/s | §3.2, §3.7 |
| P1-029 | Implement MPC mover rejection | M3 | P1-025 | 3 | Ephemeris fixtures test full-exposure path, uncertainty-scaled radius, motion PA and missing covariance; credible mover is rejected and unavailable screen blocks eligibility | §3.2, §3.7 |
| P1-030 | Implement Bayesian posterior and match tiers | M3 | P1-004, P1-026, P1-027, P1-028, P1-029 | 3 | Truth fixtures test LR, chance alignment, host hypotheses, correlated evidence and tier boundaries; aggregators do not add duplicate independent likelihood | §3.7 |
| P1-031 | Integrate evidence retry and stale state | M3 | P1-002, P1-030 | 2 | Dependency failures increment persisted attempts; cap produces `EVIDENCE_STALE`; recovered dependency creates a new assertion; stale evidence never reaches unidentified eligibility | §2.9, §3.3, §3.7 |
| P1-032 | Implement real/bogus model inference | M3 | P1-024 | 4 | One versioned model emits `real_probability` and artifact scores from six-channel cutouts; feature hashes match golden inputs; calibration/confusion/PR outputs meet the declared fixture gate | §6.1–6.6 |
| P1-033 | Implement isolation-forest anomaly model | M3 | P1-024, P1-032 | 3 | Fitted model emits anomaly score from engineered features with fixed seed/version; train/test leakage checks pass; output is labeled ranking-only, not probability | §6.1–6.3 |
| P1-034 | Implement triage and gate policies | M3 | P1-003, P1-006, P1-007, P1-031, P1-032, P1-033 | 2 | `known_posterior>=0.995` auto-closes; all other nonterminal candidates escalate; ON/OFF and stale rules pass state-table tests; priority weights remain provisional | §2.9, §3.6–3.7 |
| P1-035 | Create Phase 1 Postgres migrations | M4 | P1-034 | 2 | Migrations create only candidates, assertions, matches, triage, review actions, audit and outbox tables; upgrade/downgrade on empty Postgres passes with constraint checks | §4.5–4.7 |
| P1-036 | Implement append-only audit hash chain | M4 | P1-004, P1-035 | 2 | Canonical events hash to golden values; UPDATE/DELETE raises; decision and audit commit atomically; simulated audit failure rolls back the decision | §4.7, §12.3 |
| P1-037 | Implement candidate list and detail APIs | M4 | P1-035 | 3 | GET endpoints implement specified filters, stable cursor, limit≤200 and ETag; 100k-row benchmark meets P95<1s; detail includes matches/scores/provenance | §5.1–5.3, §7.4 |
| P1-038 | Implement confirm and reject APIs | M4 | P1-035, P1-036 | 3 | Valid reviewer action commits once with audit; missing rationale/role gets 403/422; stale ETag/evidence gets 409; idempotent retry returns the original result without a new action | §5.1–5.3, §9.3 |
| P1-039 | Implement BFF OIDC and role enforcement | M4 | P1-037, P1-038 | 3 | OIDC test issuer verifies state/nonce/PKCE; reader cannot mutate and reviewer can; backend independently rejects forged role claims; CSRF and exact CORS tests pass | §5.1, §11.1, §12.1 |
| P1-040 | Build candidate list UI | M4 | P1-037, P1-039 | 3 | `/candidates` supports scoped filters, sort and cursor navigation with accessible table/cards; API failure shows rose error and no silent empty success | §11.2–11.5 |
| P1-041 | Build candidate detail UI | M4 | P1-037, P1-039 | 3 | `/candidates/[candidateId]` renders cutouts, light curve, matches, scores and provenance links; stale evidence is visible; values link to their API evidence fields | §11.2, §11.4–11.6 |
| P1-042 | Build confirm and reject UI actions | M4 | P1-038, P1-040, P1-041 | 2 | Confirm/reject dialogs require rationale and show spinner plus emerald/rose outcome; 409 displays current evidence for re-review; double-click creates one action | §11.2–11.5 |
| P1-043 | Implement simple batch job runner | M5 | P1-034 | 2 | Runner executes replay→detection→match→score→triage with persisted checkpoints; kill/restart resumes idempotently without Argo/Flink | §2.1, §3.3–3.4 |
| P1-044 | Implement Kafka normalized-record publisher | M5 | P1-016, P1-043 | 2 | Publisher sends Avro records with Schema Registry subject and idempotency key; broker failure retains checkpoint; replay of one batch creates no duplicate committed effects | §2.5, §5.4 |
| P1-045 | Create single-namespace deployment manifests | M5 | P1-035, P1-043, P1-044 | 3 | One namespace deploys Postgres, S3-compatible store, Kafka, runner, BFF/API and UI; readiness/liveness, resource limits and secret references pass cluster validation | §2.4, §12.2 |
| P1-046 | Wire replay-to-candidate end-to-end path | M5 | P1-042, P1-043, P1-044, P1-045 | 3 | Archived fixture flows through Kafka and batch stages to UI; reviewer confirms/rejects and sees audit cursor; rerunning input preserves idempotent counts | §2.5–2.7 |
| P1-047 | Write operator runbooks and paging drill | M5 | P1-015, P1-045, P1-046 | 1 | Runbooks cover quarantine, stale evidence, 401/403, Kafka/S3/Postgres failures and restore; drill pages within 60s and records operator acknowledgement | §3.3, §7.4 |
| P1-048 | Test Postgres backup and restore | M5 | P1-045 | 1 | Backup and restore into a clean instance preserves candidates/audit and chain verification; restore report records actual RPO/RTO and any uncommitted-input effect | §2.4, §7.4 |
| P1-049 | Run 1,000-alert replay acceptance | M6 | P1-046 | 1 | Deployed path emits 1,000 valid normalized records with no acknowledged loss; four poison classes are counted and quarantined; duplicate replay changes no committed totals | §3.1–3.3, §8.3 |
| P1-050 | Run Roman injection-recovery validation | M6 | P1-023, P1-046 | 2 | Declared clean S/N≥10 cells achieve recall≥0.95 with 95% lower bound≥0.90; all other required slices publish efficiency and intervals without hidden failures | §8.2–8.3 |
| P1-051 | Evaluate real/bogus and anomaly models | M6 | P1-032, P1-033, P1-046 | 2 | Real/bogus precision≥0.98 at selected threshold on eligible slices, ECE≤0.03, PR/confusion/calibration artifacts exist; anomaly output passes leakage and ranking checks | §6.6, §8.3 |
| P1-052 | Validate catalog cross-match truth set | M6 | P1-030, P1-046 | 2 | All six sources have terminal evidence states; zero false known closures in the Phase 1 truth set; coverage/correlation/epoch/MPC cases match expected dispositions | §3.7, §8.3–8.4 |
| P1-053 | Run API and accessible UI E2E tests | M6 | P1-042, P1-046 | 2 | List/detail/confirm/reject Playwright flows pass on Chromium, Firefox and WebKit; keyboard/200% zoom/axe checks have no critical or serious violation | §8.6, §11.5 |
| P1-054 | Approve Phase 1 exit evidence | M6 | P1-049, P1-050, P1-051, P1-052, P1-053 | 1 | Exit package links all logs, data/model/config hashes and unresolved gaps; astronomer signs only after every mandatory M6 gate passes or records a blocking failure | §8.5, §10.1 |

## 4. Dependency graph

```mermaid
flowchart TD
  M0[M0 P1-001 to P1-009] --> M1[M1 P1-010 to P1-017]
  M1 --> M2[M2 P1-018 to P1-024]
  M1 --> CAT[P1-025 Catalog coverage]
  M2 --> M3MODEL[P1-032 Real bogus and P1-033 Anomaly]
  CAT --> GAIA[P1-026 Gaia]
  CAT --> IR[P1-027 2MASS AllWISE]
  CAT --> AGG[P1-028 NED SIMBAD]
  CAT --> MPC[P1-029 MPC]
  GAIA --> X[P1-030 Bayesian match]
  IR --> X
  AGG --> X
  MPC --> X
  X --> STALE[P1-031 Evidence stale]
  STALE --> TRIAGE[P1-034 Triage]
  M3MODEL --> TRIAGE
  TRIAGE --> DB[P1-035 Postgres]
  DB --> AUDIT[P1-036 Audit]
  DB --> READ[P1-037 Candidate APIs]
  AUDIT --> WRITE[P1-038 Review APIs]
  READ --> AUTH[P1-039 BFF OIDC]
  WRITE --> AUTH
  AUTH --> LIST[P1-040 List UI]
  AUTH --> DETAIL[P1-041 Detail UI]
  WRITE --> ACTIONS[P1-042 Confirm Reject UI]
  LIST --> ACTIONS
  DETAIL --> ACTIONS
  TRIAGE --> RUNNER[P1-043 Batch runner]
  M1 --> KAFKA[P1-044 Kafka publisher]
  RUNNER --> KAFKA
  DB --> DEPLOY[P1-045 Namespace]
  RUNNER --> DEPLOY
  KAFKA --> DEPLOY
  ACTIONS --> E2E[P1-046 End to end]
  DEPLOY --> E2E
  E2E --> REPLAY[P1-049 Replay gate]
  E2E --> INJECT[P1-050 Injection gate]
  E2E --> MODEL[P1-051 Model gate]
  E2E --> XMATCH[P1-052 Crossmatch gate]
  E2E --> UI[P1-053 UI gate]
  REPLAY --> EXIT[P1-054 Exit]
  INJECT --> EXIT
  MODEL --> EXIT
  XMATCH --> EXIT
  UI --> EXIT
```

## 5. Risk register

| Rank | Risk | Likelihood | Impact | Mitigation |
|---:|---|---|---|---|
| 1 | RAPID native schema differs from replay fixtures | High | High | Replay-only synthetic contract, schema fingerprint quarantine, explicit native-mapping TODO, no live enablement |
| 2 | Catalog absence or outage is mistaken for novelty | High | High | Coverage states, terminal retry/stale policy, human gate, truth-set completeness tests |
| 3 | Roman injections do not represent operational artifacts | Medium | High | Independent reviewer, diverse detector/host/edge cases, publish weak slices rather than waiver |
| 4 | Real/bogus model is biased or poorly calibrated | Medium | High | Frozen splits, PR/confusion/calibration gates, abstention and reviewer sampling |
| 5 | Floating-point/hash differences break replay | Medium | High | Canonical numeric rule, golden hashes, non-finite rejection, repeat-run tests |
| 6 | Duplicate replay creates duplicate candidates/actions | Medium | High | UUIDv5/idempotency keys, checkpoints, DB uniqueness, end-to-end duplicate tests |
| 7 | Cross-catalog evidence is double counted | Medium | High | Provenance groups and aggregator exclusion in Bayesian implementation and truth fixtures |
| 8 | OIDC or role misconfiguration permits unauthorized review | Low | High | Backend RBAC, CSRF/CORS tests, deny-by-default integration and negative-role tests |
| 9 | Kubernetes/stateful test environment is late | Medium | Medium | Early environment booking in M0, local unit tests independent of services, M5 restore/paging drills |
| 10 | Three-person team underestimates integration and review time | High | Medium | Track 52-day critical path, protect M5/M6 schedule, defer noncritical enhancements, reviewer sign-off at each milestone |

## 6. Team composition assumption

| Role | Ownership |
|---|---|
| Engineer 1: ingestion and image science | M1, M2, replay contracts, FITS extraction, injection recovery and related tests |
| Engineer 2: evidence, ML, and backend | M0 hash/policy rules, M3, Postgres/audit/API, model evaluation and cross-match truth set |
| Engineer 3: frontend and platform | OIDC/BFF/UI, Kubernetes/Kafka/S3, batch runner, runbooks, Playwright and restore drills; if only two engineers are available, Engineer 2 owns backend while Engineer 1 absorbs platform after M2 |
| Astronomer reviewer | Scope/threshold approval, fixture/truth adjudication, science validation, UI evidence review and M6 sign-off; approximately 0.4 FTE with dedicated review windows |

## 7. Definition of Done for Phase 1

Phase 1 is complete only when all statements are true:

1. All 54 tickets have linked evidence or an explicitly approved scope change.
2. The replay CLI processes 1,000 valid alerts into 1,000 schema-valid records and quarantines all four poison classes without crashing or external services.
3. RAPID science/reference/difference cutouts produce validated detections and Parquet; missing/corrupt products never generate confident science claims.
4. Gaia DR4, 2MASS, AllWISE, NED, SIMBAD and MPC produce versioned coverage-aware evidence and the Phase 1 truth set has zero false known closures.
5. One real/bogus model and one isolation-forest model produce versioned scores, frozen evaluation artifacts and declared calibration/leakage results.
6. Triage auto-closes only at `known_posterior>=0.995`; every other eligible nonterminal candidate escalates; `EVIDENCE_STALE` and gate-OFF rules pass state tests.
7. Candidate list/detail and confirm/reject are usable through real UI routes with OIDC/RBAC, ETag/idempotency protection and visible feedback.
8. Postgres audit rejects mutation, verifies its hash chain, and rolls back a decision when audit persistence fails.
9. One Kubernetes namespace runs Postgres, S3-compatible storage, Kafka, the simple batch runner, APIs and UI with no Flink, ClickHouse, LakeFS or Argo dependency.
10. Injection-recovery, model, cross-match, replay, API/UI, accessibility, paging and restore gates pass; the astronomer signs the exact evidence hashes.
11. Exoplanets, registry reporting, discovery naming, SSE, offline bundles and all other deferred capabilities remain disabled.

## 8. Open questions that block specific tickets

These are controlled blockers. The M0 or cited milestone must record an answer before dependent implementation proceeds; uncertainty must not be replaced with invented fields or services.

| Open question | Blocked ticket(s) | Required decision/evidence |
|---|---|---|
| What standalone file contains the parent §4.2 Avro schema, and what fingerprint identifies it? | P1-009, P1-012, P1-016 | M0 extracts the inline schema verbatim into the adapter package, hashes it, and records that hash in fixtures |
| What are the real archived RAPID native field names, product URIs and schema-version values? | P1-009; live work outside Phase 1 | Phase 1 uses only a named synthetic native contract; unresolved real mappings go to `TODO.md` and block live enablement, not replay |
| Which six catalog release/snapshot IDs and local coverage manifests form the Phase 1 truth baseline? | P1-025–P1-030, P1-052 | Data engineer and astronomer sign immutable snapshot manifests before adapter implementation |
| Which real/bogus model artifact, training split and calibration population are approved? | P1-032, P1-051 | Model/data cards and frozen artifact hash are approved before inference coding; otherwise M3 stops |
| Which OIDC issuer, client IDs and test roles are used in M4? | P1-039–P1-042 | Security supplies a test issuer and role fixtures; production values are not required for tests |
| Which Kubernetes cluster, S3 endpoint and Kafka/Schema Registry endpoints are used for M5? | P1-045–P1-048 | Platform records nonsecret test environment configuration before deployment tickets |
| What numeric tolerances apply to centroid, photometry and model metrics on golden data? | P1-021, P1-024, P1-050–P1-052 | Astronomer freezes tolerances and underpowered-slice handling before unblinding validation |
| Which operator receives 401/403 and stale-evidence pages, and through which channel? | P1-008, P1-015, P1-047 | Operations names the paging channel, deduplication key, acknowledgement target and escalation contact |
