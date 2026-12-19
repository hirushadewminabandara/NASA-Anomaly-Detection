# ASTRA Completion Status

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Autonomous tract queue complete; human-only items remain |
| Scope | Whole project |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | "shall" = requirement; "should" = strong default |

## 1. Summary

ASTRA (Autonomous Survey Triage, Review, and Analysis) is an autonomous
astronomical survey anomaly-detection and human-confirmed discovery system:
ingest a survey alert, extract the difference and cutouts, crossmatch six
catalogs, score it, triage it, and - only through a human gate - turn it
into a discovery report, export package, and designation. As of this
document the **autonomous tract queue is COMPLETE and CLOSED**: 10 service
packages (9 Python + web) with **1,064 passing tests**, the Phase 1
foundation (7 services + validation report + calibration checklist + exit
review), the Phase 2 scope options A/B/C plus Tracts 1-9 (live catalogs,
OIDC, WCAG audit, cleanup, exoplanet transit track, persistence scaffold,
reporting scaffold, deployment scaffold, this status document), 8 scope
notes + the WCAG audit report at the repo root, and the parent architecture
doc revised (Appendix C, 14 themes). Every milestone below was verified
against the remote commit chain, not reconstructed from memory. What is NOT
done is listed in §6 with reasons: calibration sign-off, real ML training,
first-live-run validation, blind science validation, live MAST run,
production deployment + a real OIDC IdP, registry submissions, the
screen-reader test, the MP4 publication decision, and a set of small
cleanups. All of it is human-only or needs infrastructure not present in
this environment; no further autonomous tract is recommended.

## 2. Milestone history (verified from the remote commit chain)

Walked 2026-12-17 via GITHUB_GET_COMMIT_OBJECT + GITHUB_GET_A_TREE from
HEAD `d4b060bc32b1183882ccb09c27f872040572df79` back to the initial commit
(22 commits; per-commit file counts from consecutive recursive tree diffs).
"files" = added/changed/removed paths; "blobs" = cumulative remote file
count at that commit.

| Commit | Message | Date | Files | Blobs | Notes |
|---|---|---|---|---|---|
| `b286e08` | Initial commit | 2026-12-14T13:40:54Z | +1 | 1 | repo init (README only) |
| `6c37b77` | Add validated ASTRA and exoplanet architecture | 2026-12-14T13:43:11Z | +62/~1 | 63 | the initial 63-file push; parent architecture + exoplanet track design |
| `d5fb63e` | Add Phase 1 build plan, specification, and RAPID replay adapter | 2026-12-15T04:20:52Z | +27/~1 | 90 | Phase 1 docs + ingest service |
| `7975f78` | Add cross-match service and native_detection_id spec fix | 2026-12-15T06:15:02Z | +57/~1 | 147 | crossmatch |
| `1b0c721` | Add triage service and parent state-name note | 2026-12-15T07:56:21Z | +40/~1 | 187 | triage + parent §2.9 state-name note |
| `1f3ca90` | Add anomaly scoring service | 2026-12-15T22:38:17Z | +93 | 280 | anomaly |
| `e0c7280` | Add diffextract service | 2026-12-16T00:26:26Z | +46 | 326 | diffextract |
| `04270dc` | Add Phase 1 web application | 2026-12-16T02:21:54Z | +65 | 391 | web (bff + frontend + e2e) |
| `4252cec` | Add Phase 1 integration harness | 2026-12-16T03:29:58Z | +34 | 425 | integration |
| `ec4324f` | Add Phase 1 validation wrap-up and calibration checklist | 2026-12-16T04:16:22Z | +34/~3 | 459 | validation report + calibration checklist |
| `648f02d` | Add Phase 1 exit review | 2026-12-16T04:33:28Z | +1 | 460 | exit review |
| `2684cd7` | Apply Phase 2 Option A parent-doc revision and schema alignment | 2026-12-16T05:06:32Z | +1/~3 | 461 | Option A: Appendix C, 14 themes |
| `818b73e` | Add adapter-to-diffextract FITS bridge (Phase 2 Option A) | 2026-12-16T06:12:50Z | +7/~14 | 468 | FITS bridge; integration gap-12 resolved |
| `d5c7dfc` | Add live Gaia DR4 and SIMBAD catalog adapters (Phase 2 Option B) | 2026-12-16T07:04:58Z | +23/~5 | 491 | Option B PoC |
| `481cba9` | Complete live catalog adapters for 2MASS, AllWISE, NED, and MPC (Phase 2 Option B) | 2026-12-16T07:43:26Z | +22/~9 | 513 | Option B completion = **Tract 1** |
| `e55a538` | Add OIDC authentication, session and CSRF to web (Phase 2 Option C) | 2026-12-16T09:11:17Z | +11/~20 | 524 | Option C = **Tract 2** |
| `411cbe6` | Add WCAG 2.1 AA audit and accessibility fixes (Phase 2 Tract 3) | 2026-12-17T00:19:15Z | +4/~12 | 528 | **Tract 3**: 32 violation nodes -> 0 |
| `ea81cce` | Refactor gaia/simbad onto LiveQueryAdapterBase + document BINARY2 boundary (Phase 2 Tract 4) | 2026-12-17T00:51:31Z | +1/~7 | 529 | **Tract 4** cleanup |
| `eec597f` | Add persistence layer scaffold (Phase 2 Tract 6) | 2026-12-17T02:19:07Z | +40 | 569 | **Tract 6** (pushed before Tract 5) |
| `b1e3781` | Add exoplanet transit discovery track scaffold (Phase 2 Tract 5) | 2026-12-17T05:36:07Z | +39 | 608 | **Tract 5** |
| `de910a2` | Add discovery report, export, and naming scaffold (Phase 2 Tract 7) | 2026-12-17T06:46:09Z | +36 | 644 | **Tract 7** |
| `d4b060b` | Add deployment scaffold (Phase 2 Tract 8) | 2026-12-17T08:20:33Z | +24 | 668 | **Tract 8** |

Tract 9 (this document + the root README Status refresh) lands as the next
commit on top of `d4b060b` (668 -> 669).

## 3. Autonomous tract results (Tracts 1-9)

Tract numbering follows the Phase 2 scope notes. The pre-tract Phase 2
work (Option A parent-doc revision `2684cd7`, FITS bridge `818b73e`,
Option B PoC `d5c7dfc`) is recorded in §2. Tract 6 was pushed before
Tract 5 (scope-note numbers reflect planning order, not push order).

| Tract | Scope | Status | Commit | Test delta | Files | Notes |
|---|---|---|---|---|---|---|
| 1 | 2MASS/AllWISE/NED/MPC live adapters | COMPLETE | `481cba9` (513 blobs) | crossmatch 60 -> 146 (+86 across PoC `d5c7dfc` + completion, per last verified runs) | +22/~9 | all 6 catalogs live-capable on `LiveQueryAdapterBase`; offline mock-server tested |
| 2 | OIDC + session/CSRF (web) | COMPLETE | `e55a538` (524) | web suite grew (exact split per last verified runs; final 78 after Tract 3) | +11/~20 | Authorization Code + PKCE, HttpOnly sessions, per-session CSRF, RBAC fail-closed |
| 3 | WCAG 2.1 AA audit | COMPLETE | `411cbe6` (528) | web final 78 (bff 50, frontend 24, e2e 4) per Tract 3 re-audit | +4/~12 | axe component (9) + page (3) audits; 32 violation nodes -> 0; no rule disabled |
| 4 | Cleanup (gaia/simbad on base, BINARY2 boundary, root README) | COMPLETE | `ea81cce` (529) | none (refactor; 146 crossmatch green, zero test edits) | +1/~7 | BINARY2 = documented boundary (option B): raises QUERY_FAILED, never silent zero |
| 5 | Exoplanet transit track scaffold | COMPLETE | `b1e3781` (608) | +100 (new package, own run) | +39 | BLS/TLS, vetting, classifier scaffold, registry, §4.8-verbatim schema; fixture-backed |
| 6 | Persistence layer scaffold | COMPLETE | `eec597f` (569) | +118 (new package, own run) | +40 | §4.7 9-table migration, 8 repos, CAS, audit hash chain, transactional outbox |
| 7 | Discovery report/export/naming scaffold | COMPLETE | `de910a2` (644) | +148 (new package, own run) | +36 | §4.6-verbatim schema; JSON/VOEvent/PDF export; naming; state machine; two-step sign-off |
| 8 | Deployment scaffold | COMPLETE | `d4b060b` (668) | none (scaffold; no service code touched) | +24 | 12 Dockerfiles, compose, 7 K8s YAMLs, CI matrix; YAML-validated; no daemon/cluster |
| 9 | COMPLETION_STATUS.md + README Status fix | COMPLETE | this commit (669) | none (docs only) | +1/~1 | this document; root README Status paragraph |

## 4. Full test sweep

Current counts (1,118 across 11 packages), each from its package's last
verified run - not asserted fresh:

| Package | Tests | Source of the count |
|---|---|---|
| services/ingest/rapid_replay_adapter | 44 | FITS-bridge session (39 Phase 1 + 5 cutout tests) |
| services/crossmatch | 159 | Refreshed 2026-12-18: verified green in GOAL_STATE D9 / LIVE_VALIDATION_REPORT §10 after the NED csv fix (the prior 146 was a stale Tract-4 snapshot) |
| services/triage | 92 | Phase 1 validation sweep; no code changed since |
| services/anomaly | 146 | Phase 1 validation sweep; no code changed since |
| services/diffextract | 131 | Phase 1 validation sweep; no code changed since |
| services/persistence | 118 | Tract 6 own run |
| services/exoplanet | 100 | Tract 5 own run |
| services/reporting | 148 | Tract 7 own run |
| services/integration | 61 | FITS-bridge session (56 Phase 1 + 5 bridge tests); re-verified green in Tracts 5-7 sweeps |
| services/web | 78 (bff 50, frontend 24, e2e 4) | Tract 3 re-audit |
| services/training | 41 (+10 skipped) | Fresh dev-only run 2026-12-19 (`uv sync --extra dev`; no torch/sklearn): 41 passed, 10 skipped; the 10 skips are the torch-optional train/GPU paths (torch is deliberately not a default dep) with an explicit skip reason and do not add to the passing total; all 51 pass with the train extra installed |
| **Total** | **1,118** | |

Context: the Phase 1 exit sweep was 566 (PHASE1_VALIDATION_REPORT.md §2:
ingest 39, crossmatch 60, triage 92, anomaly 146, diffextract 131,
integration 56, web 42). Growth since: +86 crossmatch (live catalogs),
+5 ingest (FITS cutouts), +5 integration (bridge), +36 web (OIDC + WCAG),
+118/+100/+148 (the three new packages). All suites are offline at test
time; dependency installation is the only network use.

Note: services/training (the ML track) joined this sweep (11 packages) and the CI pytest matrix on 2026-12-19. Dev-only count (CI shape, `uv sync --extra dev`, no torch/sklearn): 41 passed / 10 skipped; the 10 skips are the torch-optional train/GPU paths and carry an explicit skip reason, so a torch-less CI run is honest rather than a silent gap. With the optional train extra installed the full suite is 51 passed.

## 5. What is DONE and verified

- **11 service packages** (10 Python + web) with test suites; 1,118 tests
  green at their last verified runs (§4).
- **Live catalog adapters for all 6 catalogs** (Gaia DR4, SIMBAD, 2MASS,
  AllWISE, NED, MPC): fixture-mode default, live-mode config-driven,
  shared `LiveQueryAdapterBase` (rate limiter, TTL cache, circuit breaker,
  concurrency guard, footprint/stale-metadata checks, critical-event
  recording); offline mock-server tested. First-live-run items recorded,
  not guessed (§6.3).
- **Adapter -> diffextract FITS bridge**: the ingest adapter emits
  deterministic science+reference FITS cutout products per normalized
  alert (companion `cutout_manifest.json`; pinned Avro contract unchanged);
  the integration bridge sha256-verifies every cutout before loading; the
  chain now starts at the adapter (gap-12 resolved).
- **Exoplanet transit track** (Tract 5): BLS + TLS, two-pass
  preprocessing, vetting (odd/even, secondary eclipse, V-shape, centroid,
  contamination), classifier scaffold with mandatory human confirmation,
  registry reconciliation, §4.8-verbatim `TransitCandidate` schema;
  MAST/Lightkurve/transitleastsquares are documented boundaries, not
  dependencies; fixture-backed only (§6.5).
- **Persistence layer scaffold** (Tract 6): §4.7 9-table migration with
  append-only triggers, 8 repositories (Protocol + SQLite + in-memory),
  CAS, audit hash chain + verify, transactional outbox, CLI
  (migrate / verify-chain); Postgres/ClickHouse/Kafka deferred (§6.6, §7).
- **Reporting scaffold** (Tract 7): §4.6-verbatim
  `astra.discovery-report.v1`, JSON/VOEvent 2.0/PDF export (stdlib only),
  naming allocation with collision handling, §2.9 state machine, two-step
  reviewer/PI sign-off with stale-evidence handling; builds the payload,
  never submits (§6.7).
- **Deployment scaffold** (Tract 8): 12 Dockerfiles (9 Python +
  web-bff/web-frontend/mock-idp), docker-compose (ports 4000/3000/4100
  verified from source), 7 K8s YAMLs (namespace, ConfigMap, placeholder
  Secret, 2 Deployment+Service pairs, integration Job, kustomization),
  CI matrix for the 10 Python packages + web; YAML-validated; Docker not
  run (no daemon), kubectl not run (no cluster) - honest statement in
  PHASE2_DEPLOYMENT_SCOPE.md §5.
- **OIDC auth + session/CSRF + RBAC** (Tract 2 / Option C): Authorization
  Code + PKCE S256, HttpOnly SameSite=Lax sessions, per-session synchronizer
  CSRF tokens on both auth modes, operator/reviewer/pi_admin/read_only with
  fail-closed claim mapping; dev mode retained for offline tests.
- **WCAG 2.1 AA automated audit** (Tract 3): jest-axe component audits (9
  components) + @axe-core/playwright page audits (3 pages), tags
  wcag2a/wcag2aa/wcag21aa; baseline 32 violation nodes (18 component + 14
  page, per PHASE2_WCAG_AUDIT.md §2) -> 0 after fixes (aria-hidden/aria-label
  on progressbars, primary token #6366f1 -> #818cf8 for AA contrast); no
  axe rule disabled; human-only manual checks remain (§6.8).
- **Integration harness**: end-to-end chain from injected.fits through
  diffextract -> anomaly -> crossmatch -> triage -> bridge -> a zod-valid
  §4.5 candidate record; 6 catalog-completeness scenarios + 5
  concurrency/recovery scenarios from the Phase 2 validation pass; count
  verified at **61** (56 Phase 1 + 5 FITS-bridge tests; the "566 -> 568?"
  figure in an earlier task brief was a typo - the source says 56 -> 61).
- **8 scope notes + the WCAG audit report** at the repo root
  (PHASE2_FITS_BRIDGE_SCOPE.md, PHASE2_LIVE_CATALOG_SCOPE.md,
  PHASE2_OIDC_SCOPE.md, PHASE2_WCAG_AUDIT.md, PHASE2_CLEANUP_SCOPE.md,
  PHASE2_PERSISTENCE_SCOPE.md, PHASE2_EXOPLANET_SCOPE.md,
  PHASE2_REPORTING_SCOPE.md, PHASE2_DEPLOYMENT_SCOPE.md) + the parent-doc
  revision (Appendix C, 14 themes, applied in `2684cd7`).
- **Root docs**: PHASE1_VALIDATION_REPORT.md (frozen),
  PHASE1_CALIBRATION_CHECKLIST.md (86 sign-off rows across 5 modules),
  PHASE1_EXIT_REVIEW.md (frozen decision list), the 9 PHASE2_* notes above,
  and this document.

## 6. What is NOT done and why (HUMAN-ONLY LIST)

Each item: what it needs, who can do it, what must happen first.

   **Post-queue final state (2026-12-18, final goal-pass):** live validation at
   3C 273 reached **4/6 matched** (gaia_dr4, twomass, allwise, ned). ned resolved
   via the csv format path (tap_client parse_csv + content-based parsing; NED
   objdir's VOTable default is legacy pre-1.3 BINARY). Still blocked: simbad
   (HTTP 404, TAP endpoint unavailable/moved), mpc (HTTP 501, get-orb form).
   Exoplanet lightkurve extraction blocked (empty column_labels). e2e CI re-enable,
   GPU torch, and the fixture_uri cleanup were not attempted this window (budget).
   See LIVE_VALIDATION_REPORT.md §10 + GOAL_STATE.md. No human-only item claimed.

**Post-queue updates (2026-12-18, Prompt F):** the first-live-run crossmatch +
exoplanet live validation and the reference-MP4 release asset are recorded in
`LIVE_VALIDATION_REPORT.md` (repo root); items 3, 5, and 9 below are annotated
accordingly. (The task brief numbered the MP4 item as 8; by content it is item 9
- item 8 is the screen-reader/WCAG test. Mapped by content per the tree-wins rule.)

1. **Calibration sign-off.** PHASE1_CALIBRATION_CHECKLIST.md lists 86 rows
   across 5 Phase-1 modules (crossmatch, triage, anomaly, diffextract,
   integration); the triage/anomaly configs record an owner
   ("H. Dewmina (provisional; astronomer approval required before
   production)"), the crossmatch/diffextract rows (51) have none. The later
   modules (exoplanet, reporting, persistence, live-catalog) carry
   additional provisional constants in their own TODO.md files - the
   calibration owner should collect all of them. Needs: an assigned
   astronomer owner + target date (PHASE1_EXIT_REVIEW.md §8 decision 3).
   **→ Sign-off package: `CALIBRATION_SIGNOFF_PACKAGE.md` (consolidates the 86-row Phase-1 checklist + the exoplanet/reporting/persistence/live-catalog constants).**
2. **Real ML model training.** ConvNeXt real/bogus ensemble, isolation
   forest, MAE, RealNVP, calibrated stacking (anomaly); the exoplanet
   vetting classifier; the Phase-1 provisional classifier (integration
   gap-8, still deferred). All fixture-backed today. Needs: labeled
   training corpora + GPU compute; the scaffold's score-combination rule is
   a documented identity until then.
   **→ Initial training on public datasets complete (2026-12-17; acquisition+loaders commit 98a866a4, training report ML_TRAINING_REPORT.md added in this commit): exoplanet vetting MLP trained on REAL Kepler KOI (val AUC 0.811 on 1,143 held-out rows); real/bogus CNN + anomaly autoencoder ran on the synthetic generators as bounded pipeline demos (ZTF SNAD / PLAsTiCC corpora not acquired); transient classifier NOT trained (no corpus). CPU-only (torch 2.15.0+cpu; the RTX 5050 sm_120 needs a cu128 build). Production training, calibration sign-off, and blind validation still pending. Two latent scaffold torch bugs fixed at the root (to_torch, run_training) with regression tests; suite 51 passed.**
3. **First-live-run validation.** Gaia DR4 / SIMBAD / 2MASS / AllWISE / NED
   / MPC real-endpoint validation: ADQL column names, async TAP field
   contract, snapshot headers, the MPC get-orb JSON contract, BINARY2
   response check (currently raises QUERY_FAILED by design). NED TAP base
   URL and the 2MASS/AllWISE table names are explicit first-live-run items
   (crossmatch TODO 15/16/29). Needs: network + credentials; run per-catalog
   with the rate limiter on.
   **→ RESOLVED post-queue (2026-12-18; LIVE_VALIDATION_REPORT.md added in this
   commit): the six live adapters were exercised at 3C 273 (+ negative control)
   via services/crossmatch/scripts/live_validation.py. The adapters reach the real
   endpoints and the run recorded the contract mismatches verbatim (Gaia/NED HTTP
   400, MPC HTTP 501, SIMBAD local SSL trust-store; AllWISE real table discovered:
   allwise_p3as_psd; NED TAP URL confirmed: https://ned.ipac.caltech.edu/tap; 2MASS
   real table still uncertain). Adapter column-contract fixes are recorded follow-ups
   (not patched this session, per E2).**
   **→ Re-validated (2026-12-18; commit 3bb3290c): 2/6 matched at 3C 273 - 2MASS
   (fp_psc) + AllWISE (allwise_p3as_psd) now MATCH with correct negative controls
   (the Phase 1.5 table fixes work). Gaia/NED still HTTP 400 (ADQL cone-search
   beyond the table/column names), SIMBAD HTTP 404 (SSL fixed via SSL_CERT_FILE +
   certifi; endpoint/query is next), MPC HTTP 501 (get-orb form unresolved).
   See LIVE_VALIDATION_REPORT.md §8.**
   **→ Phase 2.5 retry (2026-12-18): 3/6 matched at 3C 273 (gaia_dr4 now MATCHED
   via the ADQL `1=CONTAINS` fix; twomass + allwise remain). Still blocked: ned
   (ADQL 400 fixed, now legacy BINARY VOTable serialization - the tap_client
   decodes TABLEDATA/BINARY2 only), simbad (HTTP 404, endpoint unavailable/moved),
   mpc (HTTP 501). See LIVE_VALIDATION_REPORT.md §9.**
   **→ Final goal-pass (2026-12-18): 4/6 matched at 3C 273 - ned now MATCHED
   (21 records; csv format path; objdir's VOTable default is legacy BINARY).
   Still blocked: simbad (HTTP 404 endpoint unavailable/moved), mpc (HTTP 501).
   See LIVE_VALIDATION_REPORT.md §10 + GOAL_STATE.md.**
   **→ SIMBAD mirror discovery (2026-12-19): BLOCKED, score unchanged 4/6. Both official CDS-published mirrors probed (documented discovery, not guessed): CfA Harvard (simbad.cfa.harvard.edu) read-timed-out x2 (TCP connected, no response); IDIA SA (simbad.idia.ac.za) connection-timed-out x2 (WinError 10060). Local DNS + HTTPS verified healthy (both mirrors resolve; github raw control HTTP 200), so the failure is mirror-side (CDS cybersecurity incident straining the mirrors), not local. No mirror wired (nothing reachable); the adapter stays on the CDS primary (404 under incident). Restore primary + retry mirrors when CDS recovers. See LIVE_VALIDATION_REPORT.md §13.**
4. **Blind science validation (parent §8.5).** Real data, no hints,
   astronomer judgment. Needs: real survey access + an astronomer; follows
   calibration sign-off (item 1).
   **→ Validation plan: `BLIND_VALIDATION_PLAN.md` (parent §8.5 protocol).**
5. **Live MAST/Lightkurve run.** Real TESS/Kepler/K2 products; the
   exoplanet track is fixture-backed only (MAST adapter is a documented
   boundary). Needs: MAST access + network; the exoplanet suite must stay
   offline at test time, so this is a supervised live run, not a test.
   **→ Partially resolved post-queue (2026-12-18; LIVE_VALIDATION_REPORT.md §3):
   MAST light-curve discovery validated live (42 two-minute SPOC products for TIC
   261136679, Sector 01 2018 - the parent §3.8 discovery path works). The light
   curve download/extraction hit a lightkurve version/collection API issue, so the
   package preprocess+BLS on a real LC is pending; the NASA Exoplanet Archive TAP
   registry contract was checked live (pscomppars: pl_orbper period + pl_name name
   present; the epoch column is a follow-up). The live registry is not wired (by design).**
   **-> Exoplanet detection now completes on real data (2026-12-18; commit 6905030): the flux/err units fix (`_err_scale`, so depth_snr is no longer miscalibrated to ~0 on real data) + the new `scripts/detect_transit.py` CLI (parses the downloaded SPOC FITS directly, bypassing the ragged lightkurve `.time` / empty `column_labels`) run the package preprocess+BLS end-to-end on TIC 261136679 (TESS Sector 1, 2-min, 18,279 pts): period 1.566916 d, depth 75.8 ppm, 18 transits, SDE 10.52, depth_snr 30.24, gates passed -> first-pass candidate (NOT a confirmed planet). Exoplanet suite 100/100. The legacy `live_validation.py` lightkurve extraction path remains blocked (same lightkurve bug); the working extraction lives in detect_transit.py. See LIVE_VALIDATION_REPORT.md §11.**
   **-> Part A UNBLOCKED (2026-12-19): the `live_validation.py` lightkurve path now completes end-to-end (MAST download -> FITS extraction -> contract -> preprocess -> BLS). Root cause was twofold: lightkurve's ragged `.time`/empty `column_labels`, and `download_dir` passed as a `pathlib.Path` (lightkurve calls `.rstrip()` -> AttributeError -> a 42-product `search.download()` fallback). Fix: Part A reuses detect_transit.py's FITS-first extraction + passes `str(tmpdir)`. Live run: `via fits:...s_lc.fits`, 18,279 cadences, period 1.566916 d, SDE 10.52, depth_snr 30.24, gates passed -> first-pass candidate (NOT a confirmed planet), matching detect_transit.py. Supersedes the 'legacy path remains blocked' note above. See LIVE_VALIDATION_REPORT.md section 12.**
6. **Production deployment + real OIDC IdP.** The deploy scaffold is
   static-only (no Docker daemon was available, no cluster exists; images
   are placeholders). Needs: a real cluster, image build + registry
   publish, a real IdP registration + redirect-URI registration + JWKS
   rotation handling, persistent session store (Redis/DB), split-domain
   cookie policy, TLS ingress (§5.1).
7. **Registry submissions.** TNS, ExoFOP, NASA Exoplanet Archive: human-only
   accounts and review. The reporting scaffold builds the payload and
   reconciliation state but never submits (by design, Tract 7 D11). Needs:
   confirmed candidates + account holders.
   **→ Runbook: `REGISTRY_SUBMISSION_RUNBOOK.md`.**
8. **Screen-reader / keyboard-only user test.** The automated WCAG audit is
   not a substitute (PHASE2_WCAG_AUDIT.md §5/§9): NVDA/VoiceOver/JAWS user
   test, keyboard-only review flow, cognitive/plain-language checks, 200%
   zoom reflow, motion/timing. Needs: human auditors + the sign-off block
   in that document.
   **→ Checklist: `WCAG_MANUAL_AUDIT_CHECKLIST.md` (the manual half of §5/§9).**
9. **Reference MP4 publication decision.** Stays local-only (4,651,928 B,
   excluded from every push by design). Whether to publish it as a release
   asset is a human call (PHASE1_EXIT_REVIEW.md §8 decision 6).
   **→ RESOLVED post-queue (2026-12-18): published as a GitHub release asset per
   the task - release tag `reference-mp4-v1`
   (https://github.com/hirushadewminabandara/NASA-Anomaly-Detection/releases/tag/reference-mp4-v1),
   asset label `reference-video.mp4`, 4,651,928 B, state uploaded. The asset download
   filename is the sanitized original name because the Composio upload tool derives
   the filename from the file basename (it maps the `label` to the display label). The
   MP4 remains excluded from the repo (a release asset, not a committed blob).**
10. **Reporting parent-schema gaps.** 5 recorded in
    services/reporting/TODO.md: covariance ordering convention, §9.1-vs-§4.6
    report field gaps, transit-catalog crossmatch vocabulary,
    report_signoffs column mapping, report_version. Needs: a parent-doc
    revision decision.
   **→ Proposal: `PARENT_SCHEMA_AMENDMENT_PROPOSAL.md` (A1–A6, proposal only).**
11. **.gitignore gaps.** The 2 uncovered web artifacts
    (services/web/frontend/next-env.d.ts, tsconfig.tsbuildinfo) and
    .ruff_cache/ are not in .gitignore; the root .gitignore was intentionally
    frozen in every tract. A human should decide whether to add them. **RESOLVED post-queue (2026-12-17, commit 38766d9f):** Prompt A added all three entries to the root .gitignore (next-env.d.ts, tsconfig.tsbuildinfo, .ruff_cache/); the gap is closed.
12. **Integration Windows-absolute path deps - RESOLVED (2026-12-17 CI fix
    commit, post-queue).** The GitHub Actions integration job failed with
    `error: Distribution not found at: file:///E:/AI%20PROJECT/NASA/services/diffextract`
    (the absolute Windows file:// deps cannot resolve on Linux runners; all
    other 9 CI jobs passed). Fixed: services/integration/pyproject.toml now
    declares the four siblings via `[tool.uv.sources]` relative paths - uv's
    portable form (relative PEP 508 direct references, both `file://../x`
    and bare `../x`, fail wheel-metadata resolution with "relative path
    without a working directory" - verified in a scratch project before
    touching the real one). Evidence: uv lock resolves 23 packages; uv sync
    + pytest 61 passed locally in the exact CI shape; the five-package
    `uv pip install --prefix` Dockerfile shape verified locally. The
    Dockerfile now installs the five packages together under
    /build/services with a pinned uv (the /E:/... in-image path workaround
    is retired). CI actions bumped to Node-24 majors (checkout@v7,
    setup-node@v7, setup-uv@v10.4.2 - setup-uv has no v10 major tag,
    git/ref returns 404). Second-layer CI finding (same fix series): with
    the path deps fixed, uv sync succeeded and pytest ran, but on the runner
    15 tests errored + 9 skipped + 2 skipped - the harness validates the
    assembled §4.5 record with zod via tsx from `services/web/node_modules`
    (hard error "tsx toolchain incomplete ... run npm install in
    services/web first") and test_adapter_entry runs the ingest adapter from
    its own venv; both exist on a dev machine, not on a fresh runner. The
    integration matrix entry now runs `npm ci` in services/web + `uv sync`
    in services/ingest/rapid_replay_adapter as conditional steps (the suite's
    R9 design skips loudly when they are absent; with them, all 61 are
    expected to run). Third-layer finding (same fix series): the first run
    with portable path deps reached pytest, but
    test_determinism_pinned_hashes still failed on the runner - the
    crossmatch fixture adapter embedded the ABSOLUTE checkout path in
    query_manifest_uri (`astra-fixture://E:/...` vs `/home/runner/...`),
    and those URIs travel inside CrossMatchResult.to_dict() into the
    hashed evidence payload. Fixed: new crossmatch/fixture_uri.py resolves
    the display path package-relative, then repo-root-relative, then
    absolute (machine-independent for in-repo fixtures); both URI sites
    (adapters + engine._fixture_uri) use it. The gt evidence_hash was
    re-pinned (fe4db48e...; the old 5c411dec... pin encoded the Windows
    checkout path; feature_hash unchanged - the feature vector never
    carried paths). test_adapter_entry's venv check is now platform-aware
    (.venv/bin/python on Linux - the Windows-only Scripts/python.exe check
    skipped the two adapter tests on runners even after uv sync). Locally
    verified: crossmatch 146 passed + integration 61 passed. Remaining
    optional future work: published wheels or a monorepo build kit.
13. **BFF has no /health route.** K8s uses a TCP socket probe on 4000
    instead. A human could add /api/v1/health (the §5.2 dashboard endpoint
    requires auth, so it is not probe-friendly).
14. **package.json has no engines field** (any of the 4 web packages).
    node:20-alpine was chosen by hand as the LTS baseline; align when
    engines are declared.
15. **e2e excluded from CI by choice.** The Playwright suite is offline but
    `playwright install chromium` downloads browsers and needs the three
    webServers (4100/4000/3000); a commented job body in ci.yml shows how
    to enable it. A human should decide when the CI minutes are acceptable.
16. **BINARY2 VOTable documented boundary (Tract 4, option B).** TABLEDATA
    parsing only; a BINARY2/BINARY response raises QUERY_FAILED with a
    reason (never a silent zero). Most TAP sync queries return TABLEDATA;
    if the first live run sees BINARY2, implement the full IVOA decoder.

### Sign-off packages

The five human sign-off packages (added post-queue) instrument the human-only
items above. Each consolidates the relevant sources without inventing values:

1. Calibration sign-off (item 1) → `CALIBRATION_SIGNOFF_PACKAGE.md`
2. WCAG manual audit (item 8) → `WCAG_MANUAL_AUDIT_CHECKLIST.md`
3. Blind science validation (item 4) → `BLIND_VALIDATION_PLAN.md`
4. Registry submissions (item 7) → `REGISTRY_SUBMISSION_RUNBOOK.md`
5. Parent-schema amendments (item 10) → `PARENT_SCHEMA_AMENDMENT_PROPOSAL.md`

## 7. Known limitations (from all TODO.md files, by theme)

- **Provisional numerics pending calibration** (all modules): the 86
  checklist rows plus per-module provisional constants (crossmatch
  epochs/q-over-n/priors/MPC sigma; triage artifact threshold + penalty
  magnitudes; anomaly alpha/density/bounds/priority defaults; diffextract
  PSF width ratios; exoplanet BLS/vetting/classifier thresholds; reporting
  naming/pdf defaults).
- **Synthetic fixtures throughout**: FITS cutouts (regenerable,
  sha256-verified), catalog rows, light curves, model scores, embedding
  space (4-D fixture), web mock data - all seeded and deterministic.
- **No real ML training / no real model inference**: fixture-backed
  adapters and the documented identity score-combination rule everywhere.
- **No live network at test time anywhere**: every suite is offline; live
  mode is config-gated and mock-server tested.
- **No live DB / no Postgres**: SQLite is the scaffold stand-in; Postgres
  backend, pgSphere/PostGIS spatial index, row-level security, PITR, and
  ClickHouse `detection_analytics` are deferred (persistence TODO).
- **No Kafka publisher**: the transactional outbox row is the handoff
  point; the draining publisher service is a separate tract.
- **No real OIDC IdP / no production sessions**: in-memory session store,
  no refresh tokens, split-domain cookie policy, auth rate limiting, and
  JWKS rotation are deferred (web TODO 29-34).
- **No real cloud / no image publish / no cluster apply**: deploy scaffold
  is static + YAML-validated only (deployment scope D7).
- **No registry submission / no ExoFOP upload**: reporting builds payloads,
  never submits (reporting D11).
- **No screen-reader or keyboard-only test** (WCAG §5; §6.8 above).
- **No distortion-aware WCS / no SFFT / no ZOGY**: diffextract uses
  simplified PSF-matched Gaussian subtraction (`simplified_psf_match`) and
  WCS-derived global shift (`wcs_shift_v0.1.0`), both recorded as
  scaffold algorithm identities; benchmarking is future work.
- **TAP column names + async contract + snapshot headers pending first
  live run** (crossmatch TODO 15/16/19/29/30).
- **Reporting schema gaps** (5 items, §6.10) incl. the covariance-ordering
  convention.
- **Integration path deps: RESOLVED** - portable `[tool.uv.sources]`
  relative paths replaced the Windows-absolute file:// deps (§6.12);
  single-exposure aggregation, one-detection-per-candidate, and fixed run
  clock remain documented scaffold simplifications (integration deferred-5/8/9).
- **.gitignore gaps + root README live counter**: the counter is now
  removed from the README (this tract); the .gitignore gaps remain for a
  human (§6.11).
- **Web UI deferrals**: SSE live updates, review-queue screen, saved
  searches, bulk actions, sky viewer/Aladin, exoplanet detail panels,
  LTTB downsampling, full caching policy, Zustand, ESLint (lint =
  `tsc --noEmit`), in-memory idempotency cache (web TODO 12-27).
- **Ingest synthetic contract**: the real archived RAPID native schema is
  unresolved; the adapter validates a deliberately named synthetic
  contract; live ingestion stays blocked until mappings are supplied and
  contract-tested (ingest TODO 1-7).

## 8. Sign-off block

Reviewer: __________

Role: __________

Date: __________

Decision: __________

## 9. Relationship to prior documents

- **PHASE1_VALIDATION_REPORT.md (frozen)** - the Phase 1 snapshot: six
  §8 criteria (injection-recovery PASS, calibration PENDING, coverage
  stress PARTIAL, concurrency PASS, WCAG then NOT EVALUATED, astronomer
  sign-off PENDING), the 566-test sweep, and the remaining-obligations
  list. Superseded on WCAG by PHASE2_WCAG_AUDIT.md (automated audit done,
  manual checks pending); otherwise still the §8 reference.
- **PHASE1_EXIT_REVIEW.md (frozen)** - the decision list (§8, 6 decisions).
  Status now: decision 1 (Phase 1 exit) - CONDITIONAL-GO recommended, the
  conditions map to §6 items 1/3/8; decision 2 (parent-schema revision,
  14 themes) - RESOLVED in `2684cd7` (Appendix C); decision 3 (calibration
  owner + date) - PENDING (§6.1); decision 4 (Phase 2 scope) - RESOLVED
  (A -> B PoC -> B completion -> C -> tracts 1-9, all pushed); decision 5
  (WCAG audit) - RESOLVED automated (`411cbe6`), manual sign-off pending;
  decision 6 (MP4 disposition) - PENDING (§6.9).
- **PHASE1_CALIBRATION_CHECKLIST.md (frozen)** - 86 sign-off rows across
  the 5 Phase-1 modules; predates the exoplanet/reporting/persistence/
  live-tuning provisional values, which live in the modules' TODO.md files
  (§6.1).
- **The 9 PHASE2_* notes** - the per-tract decision records (8 scope notes
  + the WCAG audit report); each is frozen after its tract's push.
- **This document** - the queue-closing status: verified milestone history,
  tract results, test sweep, the human-only list, and the sign-off block.
  It supersedes no frozen document; where it states a count, the count's
  source is named (§4).