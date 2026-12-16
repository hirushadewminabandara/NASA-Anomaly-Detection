# Phase 1 Validation Report

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-16 |
| Status | FINAL - Phase 1 validation wrap-up |
| Scope | Phase 1: all 7 services (ingest/rapid_replay_adapter, crossmatch, triage, anomaly, diffextract, web, integration) |
| Working copy | E:\AI PROJECT\NASA (remote: hirushadewminabandara/NASA-Anomaly-Detection, private) |
| Normative language | Parent specs (ASTRA_Implementation_Architecture.md, PHASE1_SPECIFICATION.md, PHASE1_BUILD_PLAN.md) are normative and were NOT modified. This report is evidence, not spec. "Must/should" statements refer to parent requirements. |

## 1. Summary

Status of the six parent section 8 criteria:

| Section 8 criterion | Status | Evidence |
|---|---|---|
| Injection-recovery | PASS | diffextract suite: point 0.0366 px / 2.57% flux / 100% recovery; extended 0.0766 px / 2.02% / 100% (section 3; synthetic fixtures) |
| Calibration | PENDING | All numerics provisional per Appendix B.6; PHASE1_CALIBRATION_CHECKLIST.md prepared (86 sign-off rows); no astronomer sign-off performed (section 6) |
| Coverage stress tests | PARTIAL | The 6 task-R2 scenarios pass (section 4); the parent section 8.4 duplicate-release state is NOT covered by the integration stress suite (crossmatch's own suite exercises release handling; full 8.4 matrix expansion deferred) |
| Concurrency and recovery tests | PASS | 5 task-R3 scenarios pass; sibling coverage cited where it exists (section 5) |
| WCAG 2.1 AA evaluation | NOT EVALUATED | No axe-core run or manual checklist performed in this session (section 7) |
| Explicit astronomer sign-off | PENDING | Checklist prepared; crossmatch/diffextract rows have no recorded owner (section 8) |

## 2. Full test sweep

Baseline sweep (before new tests) and final sweep (after), all services
green. Counts verified by summing actual pytest/vitest/playwright output,
not assumed.

| Service | Baseline tests | Final tests | Passed | Failed | Skipped | Runtime (final) |
|---|---|---|---|---|---|---|
| services/ingest/rapid_replay_adapter | 39 | 39 | 39 | 0 | 0 | 3.11s |
| services/crossmatch | 60 | 60 | 60 | 0 | 0 | 3.27s |
| services/triage | 92 | 92 | 92 | 0 | 0 | 1.17s |
| services/anomaly | 146 | 146 | 146 | 0 | 0 | 2.09s |
| services/diffextract | 131 | 131 | 131 | 0 | 0 | 24.06s |
| services/integration | 43 | 56 (+13 new) | 56 | 0 | 0 | 69.82s |
| services/web | 42 | 42 | 42 | 0 | 0 | 6.64s BFF + 29.05s frontend + 34.1s E2E |
| **Total** | **553** | **566** | **566** | **0** | **0** | - |

Web breakdown (final): 28 BFF (vitest, fastify.inject - no listener) +
13 frontend (vitest + jsdom) + 1 Playwright E2E (chromium, real servers).
Total 566 = 553 baseline + 13 new stress tests (AC6 verified against
actual output).

Sweep incident (environmental, resolved): the first sweep's
`npm run test:e2e` failed because a stale node process (PID 17120) held
port 4000; Playwright's webServer refuses an occupied port. The stale
process was killed, port 4000 freed, and the E2E re-run green (1 passed).
No project file was modified for this.

## 3. Injection-recovery

Source: `services/diffextract/tests/test_injection_recovery.py`
(`test_point_source_recovery`, `test_extended_source_recovery`), run as
part of the diffextract suite (131 passed).

| Source type | Position error | Flux error | Recovery rate |
|---|---|---|---|
| Point source | 0.0366 px | 2.57% | 100% |
| Extended source | 0.0766 px | 2.02% | 100% |

Tolerances (config): position_tolerance_pix 1.0,
flux_tolerance_fraction 0.10 - both provisional (checklist). The fixtures
are SYNTHETIC (injected into the committed reference stack); parent
section 8.2's injection-recovery matrix on REAL survey data remains a
later-phase obligation. The numbers above are Phase 1 scaffold evidence
that the differencing + photometry chain recovers injected sources, not
an accuracy claim about production data.

## 4. Coverage stress tests

New suite: `services/integration/tests/test_catalog_completeness.py`
(6 tests, all passing). Each scenario drives crossmatch -> triage ->
record assembly -> REAL web zod validation on the existing injected.fits
detection (detection + score reused from the session pipeline run; every
scenario re-runs the downstream modules against committed scenario
fixtures under `services/integration/fixtures/catalogs/<name>/`, same
deterministic candidate_id key). Parent section 8.4: expected state is
asserted for every case; none silently becomes NO_MATCH_WITHIN_COVERAGE.

| # | Scenario | Coverage states | crossmatch outcome | triage outcome | zod |
|---|---|---|---|---|---|
| 1 | ONE_CATALOG_QUERY_FAILED | gaia QUERY_FAILED, 5x NO_MATCH | evidence_state QUERY_FAILED; required_queries_terminal True (finding below); known_p 0.03 | INCOMPLETE_EVIDENCE (never PENDING_REVIEW / CONFIRMED_UNIDENTIFIED) | pass |
| 2 | ONE_CATALOG_OUTSIDE_FOOTPRINT | twomass OUTSIDE_FOOTPRINT, 5x NO_MATCH | evidence COMPLETE; utility 5/6 = 0.833 >= 0.80; known_p 0.03 (neutral - does not drop vs baseline; LR = 1 per parent 3.7) | PENDING_REVIEW (ineligible single-exposure chain) | pass |
| 3 | ONE_CATALOG_MASKED_OR_SHALLOW | allwise MASKED_OR_SHALLOW, 5x NO_MATCH | evidence COMPLETE; utility 5/6 (terminal + non-informative; finding below) | PENDING_REVIEW | pass |
| 4 | ONE_CATALOG_STALE_SNAPSHOT | simbad STALE_SNAPSHOT, 5x NO_MATCH | evidence INCOMPLETE_EVIDENCE; required_terminal True | INCOMPLETE_EVIDENCE (cannot reach PENDING_REVIEW) | pass |
| 5 | COVERAGE_UTILITY_BELOW_FLOOR | twomass + ned OUTSIDE_FOOTPRINT, 4x NO_MATCH | evidence INCOMPLETE_EVIDENCE; utility 4/6 = 0.667 < 0.80 floor; all terminal | INCOMPLETE_EVIDENCE (cannot reach PENDING_REVIEW) | pass |
| 6 | ALL_TERMINAL_NO_MATCH_BASELINE | 6x NO_MATCH (committed set) | reproduces the session pipeline exactly: NO_MATCH tier, known_p 0.03 < 0.10, COMPLETE, terminal | PENDING_REVIEW P2 (matches pinned ground truth) | pass |

Documented findings (recorded in `services/integration/TODO.md`):

- **deferred-10 (scenario 1):** the task's expected assertion
  `required_queries_terminal == False` for a QUERY_FAILED catalog
  contradicts both crossmatch and parent section 3.7: QUERY_FAILED is a
  TERMINAL coverage state (TERMINAL_COVERAGE_STATES = every state except
  NOT_QUERIED; adapter_protocol: "QUERY_FAILED is terminal but blocks
  unidentified eligibility"). The blocking semantics are enforced via
  evidence_state (QUERY_FAILED) + eligibility condition 2 + triage routing
  step 3, NOT via the terminal flag. The test asserts the module's actual
  behavior; the finding is recorded, not "fixed".
- **deferred-11 (scenario 3):** MASKED_OR_SHALLOW gets no special
  treatment in crossmatch tiers.py - it is terminal + non-informative
  (coverage-utility weight only). It blocks crossmatch's own eligibility
  condition 3 (scaffold: any MASKED_OR_SHALLOW blocks), but triage
  re-checks its own six thresholds and does not consume crossmatch's
  eligibility evaluation, so a masked catalog with utility >= floor still
  routes to PENDING_REVIEW (the single-exposure chain is ineligible
  regardless).

Every scenario's assembled record validates against the REAL web zod
schema (tsx subprocess, exit 0): the failure states still produce records
the web can render (AC2).

## 5. Concurrency and recovery tests

New suite: `services/integration/tests/test_concurrency_recovery.py`
(7 tests, all passing).

1. **B.1 caps -> EVIDENCE_STALE** (3 tests): attempt cap
   (evidence_retry_count == 3 with INCOMPLETE_EVIDENCE) -> EVIDENCE_STALE
   with STALE_ATTEMPTS_REACHED; age cap (25 h > 24 h) -> EVIDENCE_STALE
   with STALE_AGE_REACHED; below both caps (2 attempts, 1 h) -> the stale
   transition does NOT fire (INCOMPLETE_EVIDENCE). The audit event records
   the stale reason (transition_reason + 64-char event_hash), and the
   assembled record carries it in its section 4.2 evidence_stale_reason.
   EVIDENCE_STALE is terminal for automation: an already-stale evidence
   state routes via policy step 1 (EVIDENCE_STALE_TERMINAL) and never
   escalates; re-running triage on identical inputs reproduces the
   identical decision record.
2. **Re-enrichment mints a new assertion version**: starting from a stale
   candidate, `request_reenrichment` produces assertion_version + 1, a
   deterministic uuid5 successor identity (stable across calls),
   supersedes_candidate_id == the stale candidate, new_state ENRICHING,
   audit_required True; the stale record is NOT mutated (frozen dataclass,
   version intact).
3. **BFF 409-on-stale-ETag: CITED, not duplicated.** The sibling's own
   suite covers it - `services/web/bff/tests/reviewActions.test.ts`:
   "409s with the current ETag and candidate on a stale If-Match (AC1,
   R2)", "409s with a reason when the candidate is not PENDING_REVIEW
   (AC1, R4)", "409 IDEMPOTENCY_CONFLICT when the same key carries a
   different body (AC1, R3)", "accepts the parent section 5.3 body fields
   when present, and 409s them when stale". The integration test verifies
   these names exist mechanically; services/web was NOT modified (F3).
4. **Adapter checkpoint save/restore + crash-resume: CITED, not
   duplicated.** The adapter's own suite covers it -
   `test_adapter.py::test_resume_skips_processed_files`,
   `test_adapter.py::test_reset_clears_checkpoint_and_outputs`,
   `test_checkpoint.py::test_reset_removes_checkpoint`,
   `test_checkpoint.py::test_failed_write_keeps_previous_checkpoint_intact`
   (plus the full 39-test adapter suite). No genuine cross-module gap:
   the harness consumes normalized detections, not adapter checkpoints.
5. **Chain recovery after stale** (full downstream chain on the real
   injected.fits detection): STALE_SNAPSHOT catalog + B.1 attempt cap ->
   triage EVIDENCE_STALE -> assembled record (status EVIDENCE_STALE,
   evidence_state INCOMPLETE_EVIDENCE, evidence_stale_reason from the
   decision, evidence_complete False) -> real zod validation passes ->
   review-action-disabled markers verified (external_reporting_permitted
   False; the web UI disables confirm for EVIDENCE_STALE - the sibling's
   own frontend test "disables review with an amber note for
   EVIDENCE_STALE (Phase 1 section 7)" is cited, not duplicated) ->
   determinism: a second identical run produces byte-identical records
   and decisions.

Change disclosed (found by scenario 5, fixed in the work area):
`services/integration/src/integration/bridges/to_candidate.py`
hardcoded `evidence_stale_reason: None`; an EVIDENCE_STALE record now
carries triage's own `transition_reason` (the section 4.2 field exists
for exactly this). Behavior-preserving for every non-stale scenario -
the 43 pre-existing integration tests are unchanged and green.

## 6. Calibration

Status: ALL numerics provisional per Appendix B.6. See
PHASE1_CALIBRATION_CHECKLIST.md (repo root) - 86 sign-off rows:
crossmatch 21, triage 19, anomaly 13, diffextract 30, integration 3
scope notes; parent-fixed values (tier boundaries, section 3.7
eligibility conditions, section 4.3 5-sigma formula, auto-close 0.995)
are excluded from sign-off per the task R5 rule and listed per-module
for transparency.

The recorded provisional calibration owner (triage + anomaly configs) is
"H. Dewmina (provisional; astronomer approval required before
production)". crossmatch and diffextract record NO owner field - an
astronomer owner must be assigned before sign-off.

The integration harness's synthesized model-fixture scores
(real_probability 0.97, anomaly_score 0.85, ood_score 0.15) are scenario
values synthesized for the fixture models (integration TODO deferred-3),
NOT calibrated measurements. They must not be read as evidence of model
calibration.

## 7. WCAG 2.1 AA

Status: NOT EVALUATED in this session. The web scaffold was built to the
parent section 11.d non-functional requirements, but no accessibility
audit (axe-core run, manual checklist, screen-reader pass) has been
performed. Listed as a pending obligation before production (section 9).

## 8. Astronomer sign-off

Status: PENDING. Point at PHASE1_CALIBRATION_CHECKLIST.md (sign-off
block at the end). The full backlog in one place:

- services/web/TODO.md: 10 real parent-schema gaps + 18 deferred scope
  notes + 0 invented-field workarounds. NOTE: the task expected "5 open
  spec questions" from this file; the actual text carries 10 real gaps -
  the text wins, the discrepancy is recorded here.
- services/diffextract/TODO.md: 6 real gaps + 16 deferred scope notes +
  0 invented-field workarounds.
- services/integration/TODO.md: 13 real parent-schema gaps + 12 deferred
  scope notes (9 original + 3 new from stress testing: deferred-10/11/12)
  + 0 invented-field workarounds.
- services/crossmatch/TODO.md: 4 provisional constants + simplifications
  + verification items.
- services/triage/TODO.md: 5 real gaps + 9 deferred scope notes + 0
  invented-field workarounds.
- services/anomaly/TODO.md: 11 real gaps + 8 deferred scope notes + 0
  invented-field workarounds.
- services/ingest/rapid_replay_adapter/TODO.md: 7 schema/contract gaps.

## 9. Remaining obligations before production

- WCAG 2.1 AA audit (axe-core + manual checklist) - section 7.
- Calibration approval: astronomer sign-off on the 86 checklist rows;
  assign owners for the crossmatch/diffextract rows.
- Parent section 4.5 revision: the accumulated real gaps (priority_inputs
  / queue_tier / config_hash homes, candidate_id format, evidence_state
  placement, binary conformal set, model_versions classifier, zero
  placeholders for code_commit/container_digest, cutout manifest URI,
  designation tool, survey-value divergence, zod extension subset).
- Adapter -> diffextract FITS bridge (integration TODO gap-12): the
  ingest adapter emits normalized alert packets, not FITS cutouts; the
  chain currently starts at diffextract.
- Live catalog/archive integration (the Phase 1 catalogs are synthetic
  fixtures; q/n + priors must be calibrated on held-out truth - parent
  section 3.7).
- OIDC / auth for the BFF + frontend (Phase 1 runs unauthenticated
  locally).
- Section 8.4 duplicate-release stress scenario (coverage stress PARTIAL).
- Section 8.5 science validation phase (later phase).
- Persistence, Kafka, APIs (integration TODO deferred-7).
- Injection-recovery matrix on REAL survey data (section 3: synthetic
  fixtures only).
