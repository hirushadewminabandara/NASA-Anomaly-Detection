# Phase 1 Exit Review — ASTRA

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-16 |
| Status | Draft for review |
| Scope | Phase 1 exit decision |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | "shall" = requirement; "should" = strong default |

This is a decision document for the project owner / astronomer reviewer.
It consolidates what Phase 1 proved, what is outstanding, and the options
for exiting Phase 1. It is not a re-statement of
PHASE1_VALIDATION_REPORT.md (evidence) or PHASE1_CALIBRATION_CHECKLIST.md
(the sign-off instrument); it points at both. All counts below were read
from the actual files on 2026-12-16 (task R2: file text wins over any
prompt suggestion).

## 1. Executive summary

**What Phase 1 proved.** Seven services exist and pass: 566 tests across
7 services (ingest/rapid_replay_adapter 39, crossmatch 60, triage 92,
anomaly 146, diffextract 131, web 42, integration 56), all green in the
final sweep. The end-to-end fixture chain runs from `injected.fits`
through diffextract, anomaly, crossmatch and triage to a zod-valid
§4.5 candidate record plus triage decision: `PENDING_REVIEW`, queue tier
P2, priority 0.605, deterministic across runs (fixed run clock; pinned
feature/evidence hashes). The 13-test stress suite proves the failure
paths: six catalog-completeness scenarios (query failure, outside
footprint, masked/shallow, stale snapshot, coverage below floor,
no-match baseline) and five concurrency/recovery scenarios (B.1 caps to
EVIDENCE_STALE, re-enrichment versioning, cited BFF 409 and adapter
checkpoint coverage, chain recovery after stale) — every failure state
still produces a record the web can render (real zod validation, exit 0).
Injection recovery on synthetic fixtures: point 0.0366 px / 2.57% / 100%,
extended 0.0766 px / 2.02% / 100%.

**What is NOT done.** WCAG 2.1 AA audit (NOT EVALUATED); calibration
sign-off (PENDING — 86 rows, two modules without an owner); parent §4.5
revision (52 accumulated real gap items); adapter→diffextract FITS bridge
(the chain starts at diffextract); live catalog/archive integration (all
catalog data is synthetic); OIDC (the web runs unauthenticated); §8.4
duplicate-release stress scenario; injection-recovery on real survey
data.

**Recommendation: CONDITIONAL-GO for Phase 1 exit.** The Phase 1 exit
criteria (working code, test evidence, validation report, calibration
instrument) are met. The conditions gate *production readiness*, not
Phase 2 start (per the validation report's own framing):

1. Calibration sign-off on the 86 checklist rows, with an owner assigned
   for the crossmatch (21 rows) and diffextract (30 rows) entries, before
   any production-facing work begins.
2. A scheduled WCAG 2.1 AA audit, completed before any public deployment.
3. Approval of the parent-schema revision list (§4) before live catalog
   integration starts — §4.1 candidate_id format and §4.5 catalog-row
   shape are prerequisites for Option B.
4. The adapter→diffextract FITS bridge (integration gap-12) scoped as the
   first engineering item of Phase 2 Option A.

A NO-GO would misstate the evidence (566 green tests, validated chain,
recorded stress findings); an unconditioned GO would misstate the
obligations (no accessibility audit, no calibration approval, no
astronomer sign-off yet). CONDITIONAL-GO is the honest position, and §3
statuses are unchanged by it (no PENDING item is marked PASS anywhere in
this document).

## 2. Phase 1 deliverable inventory

File counts are pushable/tracked files on disk (build artifacts,
gitignored generated files, and the four regenerated `uv.lock` files
excluded); test counts are the final sweep of 2026-12-16.

| Module | Tests | Files | Key output | Status |
|---|---|---|---|---|
| services/ingest/rapid_replay_adapter | 39 | 25 | Normalized alert packets (astra.alert.normalized.v1), checkpoint save/restore + resume, quarantine, retry policy | complete |
| services/crossmatch | 60 | 55 | Bayesian catalog crossmatch, identity tiers (0.10/0.90/0.995 parent-fixed), coverage utility, evidence states, six catalog adapters | complete |
| services/triage | 92 | 40 | Ten-step policy routing, priority + queue tiers, B.1 stale caps (3 attempts / 24 h), exploration reserve, hash-chained audit events | complete |
| services/anomaly | 146 | 93 | Conformal real/bogus + OOD + anomaly scores, abstention preservation, feature hashing, priority inputs | complete |
| services/diffextract | 131 | 46 | Difference imaging, source extraction, photometry, injection recovery (synthetic fixtures) | complete |
| services/web | 42 | 65 | Fastify BFF + zod schema, Next.js frontend, Playwright E2E, review actions with idempotency + ETag conflict handling | complete |
| services/integration | 56 | 66 | Cross-module chain (diffextract→anomaly→crossmatch→triage→§4.5 record→real zod), boundary compatibility report, 13 stress/recovery tests | complete |
| PHASE1_VALIDATION_REPORT.md | — | 1 | §8 criterion statuses, test sweep, stress evidence, obligations | complete |
| PHASE1_CALIBRATION_CHECKLIST.md | — | 1 | 86 sign-off rows + parent-fixed exclusions + sign-off block | complete (awaiting sign-off) |
| Parent docs (architecture, Phase 1 spec, build plan) | — | 3 | Normative specs — unchanged throughout Phase 1 | reference |
| **Total** | **566** | **390 service files + 5 docs** | 7 services, 2 validation docs, 3 parent docs | — |

## 3. §8 validation status (from PHASE1_VALIDATION_REPORT.md)

| §8 criterion | Status | One-line evidence |
|---|---|---|
| Injection-recovery | PASS | Point 0.0366 px / 2.57% / 100%, extended 0.0766 px / 2.02% / 100% (diffextract suite; synthetic fixtures) |
| Calibration | PENDING | 86 rows in PHASE1_CALIBRATION_CHECKLIST.md; no astronomer sign-off performed |
| Coverage stress tests | PARTIAL | 6 task-R2 scenarios pass; §8.4 duplicate-release state not covered by the integration stress suite |
| Concurrency and recovery tests | PASS | 5 scenarios pass; BFF 409 and adapter checkpoint coverage cited from sibling suites |
| WCAG 2.1 AA evaluation | NOT EVALUATED | No axe-core run or manual checklist performed in this session |
| Explicit astronomer sign-off | PENDING | Checklist ready; crossmatch/diffextract rows need an owner assigned |

## 4. Accumulated parent-schema gaps (the revision backlog)

Consolidated from the module TODOs (counts verified against the files):
integration 13 real gaps, web 10, diffextract 6, anomaly 11, triage 5,
ingest 7 — **52 real gap items**, consolidated into the 14 revision
themes below. crossmatch's TODO carries 4 provisional constants + 6
simplifications + 3 verification items (scaffold notes, not parent-schema
gaps; they live in the calibration checklist). Invented-field
workarounds: 0 across every module. Priorities use the task's scale:
**blocking** (Phase 2 live integration), **cosmetic**, **deferred**.

| # | Theme | Proposed resolution (one line) | Source | Priority |
|---|---|---|---|---|
| 1 | §4.5 field homes: priority_inputs, queue_tier, config_hash, conformal_set (REAL/ARTIFACT), ood model version, known_but_anomalous, crowded_field_ambiguity have no §4.5 block | Add an optional `provisional_policy` + `extension` contract to §4.5 carrying these with exact module field names; keep the zod three-key subset as the minimum | integration gap-1/4/5; web gaps 1/2/9; anomaly TODO | deferred (records pass today via the extension subset) |
| 2 | §4.5 extension-block contract undefined (zod strips unknown keys; only {queue_tier, priority_inputs, config_hash} validated) | Define the extension contract in §4.5 and extend the web zod schema to the full carried set | integration gap-11; web TODO | blocking (web schema revision) |
| 3 | §4.1 candidate_id format: uuid (parent) vs string ids (web mocks); integration pins a UUIDv5 derivation | Fix the uuid format in §4.1; retire the string-id mocks or document them as display aliases | integration gap-2 | blocking (id consistency across services) |
| 4 | §4.5 catalog-row shape: nullable hypothesis vs zod `.optional()` (null rejected); matches[] nesting (real) vs flattened (mocks) | Specify the nested matches[] shape in §4.5; make hypothesis/identity_tier/posterior optional-and-omitted (never null) | integration gap-13; web TODO | blocking (Option B) |
| 5 | §4.5 survey value vocabulary: ROMAN-SIM (real modules) vs ROMAN_SIMULATED (web mocks) | Fix one vocabulary in §4.5 (real-module value wins); update mocks | integration gap-10 | cosmetic |
| 6 | §4.5 evidence_state placement: emitted inside the crossmatch block, required at §4.2 top level; bridge duplicates it | State the single home (§4.2) in the parent doc and drop the duplication, or document the deliberate duplication | integration gap-3; web gap 4 | deferred (working duplication) |
| 7 | §4.3/§4.4 ownership: ingested_at_ms has no field-level owner (diffextract emits None); replay receipt timestamp vs occurred_at; raw manifest URI source; artifact mapping | Assign each §4.2/§4.3 field a producing module in the parent doc | diffextract TODO; ingest items 3/4 | deferred (persistence phase) |
| 8 | §3.4 registration: scaffold uses scipy shift + Gaussian kernel; SFFT/ZOGY and distortion-aware registration not implemented | Keep as a documented scaffold simplification; schedule SFFT/ZOGY for the accuracy phase | diffextract TODO | deferred |
| 9 | §2.9 state machine lacks EVIDENCE_STALE (a Phase 1 B.1 addition; §2.9 shows only INCOMPLETE_EVIDENCE → ENRICHING recovery) | Add EVIDENCE_STALE + the re-enrichment successor edge to the §2.9 diagram and §3.7 state list | architecture §2.9; triage stale.py; PHASE1_SPEC B.1 | blocking (cheap doc fix; state-vocabulary consistency) |
| 10 | §4.2 deployment placeholders: code_commit/container_digest have no Phase 1 source (zero placeholders); §4.2 requires them | Defer real values to the deployment pipeline; keep the documented zero placeholders until then | integration gap-6; ingest item 5 | blocking (deployment pipeline, Phase 2+) |
| 11 | Adapter → diffextract FITS bridge: the adapter emits normalized alerts, not FITS cutouts (0 .fits in the ingest tree); the chain starts at diffextract | Build the alert→FITS-cutout bridge (or a documented contract for how ingest feeds diffextract) as the first Phase 2 engineering item | integration gap-12 | blocking (full-chain Phase 2) |
| 12 | Phase 1 spec Appendix B dispositions: B.1 (stale caps implemented 3/24 h + EVIDENCE_STALE terminal — fold into §2.9/§3.7), B.2 (gate ON in Phase 1; gate-OFF policy still unspecified), B.3 (canonical-JSON rules implemented), B.4 (exoplanet per-transit S/N floor — deferred with the classifier, gap-8), B.5 (tier boundaries parent-fixed 0.10/0.90/0.995 — cross-referenced in the checklist), B.6 (weights flagged; the checklist is the sign-off instrument), B.7 (401/403 operator paging — fold into Option C OIDC work) | Revise the parent doc per each disposition; none blocks Phase 2 start except B.1's §2.9 fold-in (theme 9) | PHASE1_SPECIFICATION Appendix B | mixed (doc revision) |
| 13 | internal_designation source: designation tool out of Phase 1 scope; provisional sha256 derivation (ASTRA-2026-NNNNNN) | Define the designation policy (tool or derivation) in §4.5 before any public naming | integration gap-9; web gap 15 | deferred |
| 14 | Cutout product: cutout_manifest_uri is a placeholder (memory://); web SVG cutouts are a frontend mock | Specify the cutout product (format, storage, manifest) in §4.5/§4.4 before evidence persistence | integration gap-7 | blocking (evidence persistence) |

## 5. Calibration backlog summary (from PHASE1_CALIBRATION_CHECKLIST.md)

- **86 sign-off rows** across 5 modules: crossmatch 21, triage 19,
  anomaly 13, diffextract 30, integration 3 scope notes. Parent-fixed
  values (tier boundaries, §3.7 eligibility conditions, §4.3 5-sigma
  formula, auto-close 0.995) are excluded from sign-off per the task R5
  rule and listed per-module for transparency.
- **Owners:** triage and anomaly rows carry the recorded provisional
  calibration owner ("H. Dewmina (provisional; astronomer approval
  required before production)"). **crossmatch (21 rows) and diffextract
  (30 rows) — 51 of 86 — have NO owner recorded**; an astronomer owner
  must be assigned before sign-off can start.
- The integration harness's model-fixture scores (real_probability 0.97,
  anomaly_score 0.85, ood_score 0.15) are **synthesized scenario values**
  (integration TODO deferred-3), not calibrated measurements — they must
  not be read as evidence of model calibration.
- **Sequencing recommendation:** calibration sign-off should precede any
  production-facing work. It gates production readiness (together with
  the WCAG audit), not Phase 2 start; but no live-catalog thresholds
  (q/n, priors) can be trusted in production until the crossmatch rows
  are signed off on held-out truth data.

## 6. Known limitations / deferred items (integration TODO)

Compact summary by theme; the full list is
`services/integration/TODO.md` (13 real gaps + 12 deferred notes + 0
invented-field workarounds).

| Theme | Items | Note |
|---|---|---|
| Field homes | gap-1, gap-3, gap-4, gap-5, gap-11 | priority_inputs/queue_tier/config_hash/conformal_set/ood have no §4.5 home; carried in `extension` with exact module names; zod validates the three-key subset |
| Catalog shape | gap-13 | null hypothesis rejected by zod `.optional()`; bridge omits null-valued optional keys |
| Adapter boundary | gap-12 | ingest emits alerts, not FITS; chain starts at diffextract (theme 11 above) |
| Synthetic fixtures | deferred-2, deferred-3, deferred-4 | light curve synthesized from a seeded template; model scores synthesized; catalog fixtures integration-owned |
| Single-pass assumptions | deferred-5, deferred-6, deferred-8, deferred-9 | one exposure per candidate; anomaly before crossmatch (known_but_anomalous stays False); one detection per candidate; fixed run clock |
| Bridge synthesis | deferred-1 | sharpness/fwhm/amplitude are documented approximations to fit anomaly's feature bounds |
| Scope | deferred-7 | no persistence, no Kafka, no APIs (Phase 1 task rule) |
| Stress-test findings | deferred-10, deferred-11, deferred-12 | QUERY_FAILED is terminal (blocking via evidence_state + eligibility, not the flag); MASKED_OR_SHALLOW is utility-only in tiers.py; record retry/attempt fields are single-pass values |

One fix was made during validation (disclosed in the TODO):
`to_candidate.py` `evidence_stale_reason` was hardcoded `None`;
EVIDENCE_STALE records now carry triage's own `transition_reason`.
Behavior-preserving for every non-stale scenario.

## 7. Phase 2 scope options

**Option A — Parent §4.5/§4.1 revision + schema alignment + re-run
integration.** Revise the parent docs per the §4 backlog (themes 1-6,
9-10, 12-14), align the module schemas/mocks, re-run the full integration
suite. Tradeoffs: low-risk, no new external dependencies, removes the
accumulated backlog and unblocks B and C; it is documentation + test work,
so it produces no new science capability by itself.

**Option B — Live catalog integration.** Real Gaia/NED/SIMBAD/AllWISE/2MASS/MPC
queries behind a rate-limited adapter, replacing the synthetic catalog
fixtures. Tradeoffs: removes the synthetic-catalog limitation and enables
real q/n + prior calibration on held-out truth; requires network access,
credentials, and rate-limit management; blocked by Option A's decisions
(§4.1 candidate_id format, §4.5 catalog-row shape, survey vocabulary).

**Option C — OIDC + real session/CSRF for the web.** Replace the dev-auth
stub with a real identity provider; fold in B.7 (401/403 operator paging).
Tradeoffs: removes the unauthenticated-dev limitation and is a hard
production gate; requires an identity provider decision; mostly web-scoped,
but the §4.5 id/shape decisions affect the BFF contract, so some Option A
alignment is prerequisite.

**Sequencing recommendation: A first.** The parent-schema revision is a
prerequisite for both B and C (candidate_id format and catalog-row shape
gate B; the §4.5 contract gates the BFF work in C). The WCAG audit and
calibration sign-off run **in parallel with A** and gate production
readiness, not Phase 2 start. After A: B before C if the science deadline
dominates (live catalogs unblock calibration truth data); C before B if
security/compliance dominates. A defensible combination: A ∥ (WCAG +
calibration owners) → B → C.

## 8. Decision requested

The reviewer must make these explicit decisions:

1. **Accept Phase 1 exit** — GO / CONDITIONAL-GO / NO-GO (this draft
   recommends CONDITIONAL-GO with the four §1 conditions).
2. **Approve the parent-schema revision list** (§4, 14 themes) or amend
   it.
3. **Assign a calibration owner and target date** for the 86 checklist
   rows — including owners for the 51 crossmatch/diffextract rows that
   have none.
4. **Choose the Phase 2 scope option** — A / B / C / combination (this
   draft recommends A first, with WCAG + calibration in parallel).
5. **Schedule the WCAG 2.1 AA audit** (tooling + auditor + date).
6. **Confirm the reference MP4 disposition** — remains local-only, or
   published as a release asset (optional; currently excluded from the
   repository by design).

## 9. Sign-off block

Reviewer: __________

Role: __________

Date: __________

Decision: __________
