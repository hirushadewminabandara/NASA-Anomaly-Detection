# Crossmatch TODO — provisional constants, scaffold simplifications, open items

Recorded per the build-plan rule: anything not fixed by parent §3.7/§4.5 or
Phase 1 §4.2 is logged here instead of being silently guessed. Nothing below
blocks Step 2; all are calibration/verification items for later phases.

## Provisional constants (config values chosen by the scaffold, not by spec)

1. **`epochs` propagation thresholds** — parent §3.7 names the triggers
   (long baselines, high proper motion, near-polar positions, significant
   parallax) but gives no numbers. Scaffold defaults in `config.example.yaml`:
   `tangent_plane_max_baseline_years: 10.0`, `near_pole_abs_dec_deg: 80.0`,
   `tangent_plane_max_shift_arcsec: 3600.0` (1 degree),
   `missing_pm_uncertainty_arcsec: 0.1`, `near_pole_rafactor_cap: 10.0`.
   Verify against parent §3.7 wording; recalibrate with real data.
2. **Per-catalog `q_over_n`** — density-ratio constants are placeholders.
   Gaia was raised 100 -> 200 so a peak fixture LR clears the CONFIRMED
   boundary (0.995) at pi_K = 0.03; other catalogs left at spec defaults.
   Must be estimated from depth/magnitude/color/Galactic-latitude background
   densities (parent §3.7) before any production use.
3. **`hypothesis_priors`** — parent §3.7 fixes no values (priors are to be
   learned and calibrated on held-out truth data). Scaffold correction:
   `CHANCE_ALIGNMENT` reduced 0.05 -> 0.045 because the original set summed
   to 1.005 (the loader rejects non-unit sums). `known_hypotheses`
   (pi_K = 0.03: SAME 0.02 + KNOWN_TRANSIENT 0.005 + SSO 0.005) unchanged.
   Full calibration pending truth data.
4. **MPC `ephemeris_sky_sigma_arcsec: 1.0`** — placeholder for the ephemeris
   uncertainty term in the MPC aperture formula.

## Scaffold simplifications (documented in code, deferred)

5. **`many_way_posterior` normalization** — hypotheses with no likelihood term
   contribute no mass to the denominator (their prior is not folded in as
   LR = 1). Documented in `likelihood.py`; full-hypothesis-set normalization
   deferred to the calibration phase.
6. **3D space-motion model** — heliocentric two-body propagation (no
   perturbations), linearized tangent-plane projection of the propagated
   state; position-velocity coupling beyond the linear term ignored. Adequate
   for scaffold baselines; replace with the exact treatment when 3D becomes
   load-bearing.
7. **MPC fixture `extra.ephemeris.sky_sigma_arcsec`** — carried through to
   `CatalogMatch.extra` but the adapter aperture uses the config value
   (`ephemeris_sky_sigma_arcsec`), not the per-fixture value. Docstring/code
   mismatch; decide which wins during calibration.
8. **Solar-system screen enum** — RESOLVED (2026-12-15, pre-push verification):
   the engine uses the parent §3.7 taxonomy verbatim — `SCREENED_CLEAR`,
   `POSSIBLE_MOVING_OBJECT`, `SCREENING_UNAVAILABLE` (engine.py
   `_solar_system_screen`; eligibility conditions 2 and 5 match parent §3.7
   rules 2 and 5). The scaffold name `NO_MPC_EPHEMERIS` never existed in
   `src/` or `tests/`; it survived only in stale README/TODO prose, now
   corrected. No code change was needed.
9. **`quality_flags`** — carried on the candidate record but no flag-based
   gating is implemented (e.g. saturated/blended exposures). Parent §4.5 may
   require flag semantics; verify and implement if so.
10. **Coverage utility** — implemented as the fraction of terminal required
    catalogs; verify against the parent §3.7 utility definition.

## Verification items

11. Re-read parent §4.5 (candidate record) and Phase 1 §4.2 (evidence-state
    fields) field-by-field against `engine.CrossMatchOutcome.to_dict()` and
    `adapter_protocol` dataclasses; the session that wrote them was compacted,
    so field-level conformance was checked against the pre-compaction reading,
    not re-verified after the epoch rewrite.
12. Fixture scenario targets (P(K) ~= 0.9966 CONFIRMED, ~= 0.03 NO_MATCH,
    AMBIGUOUS band, mover screen) are design targets chosen when generating
    fixtures; they exercise the code paths, they are not acceptance values.
13. `algorithm_version` is `astra.crossmatch.scaffold.v1`; bump when any
    scoring/propagation semantics change (evidence hashes depend on it).

## Phase 2 Option B (live catalog PoC) follow-ups

Recorded per AC8 (categorized; 0 invented-field workarounds — every live
field is a `CatalogAdapter` protocol field, and documented defaults are
grounded in config values):

14. **VOTable BINARY2 - RESOLVED (post-queue cleanup, 2026-12-17; option A implemented)**
    - The stdlib-only BINARY2 decoder is implemented in `live/tap_client.py`
      (`_parse_binary2` + `_b2_value`): per-row MSB-first NULL bitmap
      (ceil(N/8) bytes, bit 1 = NULL), big-endian numeric values
      (unsignedByte/short/int/long/float/double/floatComplex/doubleComplex),
      4-byte big-endian length-prefixed variable `char` (ASCII) and
      `unicodeChar` (UTF-16-BE), NUL-padded fixed-width strings, ASCII
      T/F/? `boolean` bytes, and 0x08-bit `bit` values. `tap_client.py`
      remains stdlib-only (no heavy dep added), per this note's original
      constraint.
    - Wire model provenance: derived from the IVOA VOTable 1.3+ BINARY2
      serialization (BINARY2 was introduced in VOTable 1.3, not 1.4 - this
      note previously said 1.4) and cross-checked byte-for-byte against
      `astropy.io.votable`'s reader (astropy 8.0.3, the reference VO
      implementation) before commit: hand-built payloads for every datatype
      + NULL positions parsed identically in both readers. 14 committed
      tests in `tests/test_tap_client.py` (suite: 159 passed).
    - Documented boundaries (explicit `TapError`, never a silent zero -
      parent 3.2): legacy BINARY (pre-1.3) still raises; array columns
      raise; truncated streams and bad base64 raise. String NULLs: astropy
      ignores the row bitmap for char/unicodeChar (its issue 8995) and
      returns '' unmasked; this decoder normalizes empty strings to None
      (matching the TABLEDATA path's empty-cell -> None rule).
    - Most TAP sync queries still return TABLEDATA (Gaia/SIMBAD default);
      the first live run should confirm which serialization each service
      actually returns (validation item, PHASE2_LIVE_CATALOG_SCOPE.md).
15. **Gaia/SIMBAD ADQL column names** — the PoC column sets follow the
    parent §3.2 table descriptions; validate against the live services on
    the first real run. A missing expected column → `QUERY_FAILED` (schema
    drift), never coerced silently. (scope note boundary 2)
16. **Async TAP field names** — submit/phase/results form fields follow
    IVOA TAP 1.1 as implemented; first-live-run validation item. The
    per-candidate path uses SYNC TAP (unambiguous). (scope note boundary 3)
17. **Gaia per-source positional covariance** — the PoC uses the configured
    `systematic_floor_arcsec` as a documented scaffold default (gaia_source
    carries no per-source covariance columns in the PoC selection); parse
    per-source uncertainties when live (parent §3.2 "include covariance").
    (scope note boundary 4)
18. **SIMBAD morphology mapping** — simple otype/main_type → GALAXY/POINT;
    SIMBAD's richer type system is a follow-up refinement.
    (scope note boundary 5)
19. **STALE_SNAPSHOT activation** — requires a response-carried snapshot
    date (PoC: `X-SIMBAD-Snapshot-Date` header); the release-manifest
    endpoint check (parent §3.2's 24 h/6 h cadences) is a follow-up.
    (scope note boundary 6)
20. **OUTSIDE_FOOTPRINT / MASKED_OR_SHALLOW / BELOW_LOCAL_DEPTH live
    detection deferred** — the states exist in the protocol; live detection
    needs per-catalog footprint/depth/mask metadata (not yet sourced).
21. **Critical health events (401/403)** — recorded on the adapter
    (`critical_events` + hook); wiring into the live-ops health pipeline is
    a follow-up (parent §3.3 "emit critical health event").
22. **Disk cache persistence deferred** — in-memory TTL cache only.
23. **Remaining 4 catalogs (2MASS, AllWISE, NED, MPC)** — DONE
    (2026-12-16, Option B completion): implemented on the shared
    `LiveQueryAdapterBase` (scope note D8–D11). NED's stricter limits
    (at most 1 query/s, one automated query at a time) enforced via the
    token bucket + `ConcurrencyGuard` (concurrency=1); MPC uses the
    single-object `get-orb` JSON path with SCREENING_UNAVAILABLE for
    missing covariance / stale ephemeris (never automatic clearance).
    Live mode now covers all 6 required catalogs.
24. **Per-catalog rate budget scoping** — the limiter/breaker are
    per-adapter-instance (one instance per catalog per §3.2); a shared
    per-process budget across catalogs is a live-ops design decision.
25. **~~Refactor gaia_dr4_live / simbad_live onto `LiveQueryAdapterBase`~~**
    RESOLVED (Tract 4, 2026-12-17): both moved onto the shared base - pure
    refactor, behavior identical (146 crossmatch tests green: 60 fixture
    untouched + the live/all-catalog suites; zero test edits). They keep
    their pre-base specifics via small overrides: the `DR4` / `simbad-live`
    release defaults (`_release`) and SIMBAD's own `X-SIMBAD-Snapshot-Date`
    staleness contract (`_stale_snapshot`). All 6 catalogs now share the same
    wiring (limiter, TTL cache, circuit breaker, ConcurrencyGuard,
    footprint/stale metadata checks, critical-event recording). Design record:
    PHASE2_CLEANUP_SCOPE.md (repo root).
26. **Wire `QueryConstraints.designation` from the candidate record** —
    the MPC live path resolves by designation; the engine currently passes
    "" (the candidate record carries an internal designation, not an MPC
    target designation — wire when the upstream schema provides one).
27. **MPC ephemeris position propagation** — the resolved match carries
    the candidate position (PoC); local ASSIST/REBOUND propagation +
    candidate-vs-SSO position check is a follow-up (parent §3.2).
28. **IRSA/NED footprint + snapshot metadata sources** — OUTSIDE_FOOTPRINT
    / STALE_SNAPSHOT currently activate only from conditional response
    headers (`X-Footprint-Status`, `X-Snapshot-Date`); the live services'
    footprint/snapshot metadata endpoints are the follow-up (scope note
    D8/D10).
29. **First-live-run validation items (completion session)** — NED TAP
    endpoint URL (parent names protocol + table, not URL); 2MASS/AllWISE
    table names (`twoimp`/`allwise` placeholders); MPC get-orb JSON field
    contract (`objectName`, `elements.MJD`, `covariance`). Same category
    as items 15/16; a missing expected column/field → QUERY_FAILED (schema
    drift), never coerced silently.
30. **MPC snapshot staleness** — uses `elements.MJD` age vs
    `snapshot_max_age_h` (24 h example, the parent's daily-refresh
    cadence); the daily MPC mirror / release-manifest check (§3.2) is a
    follow-up.

## First-live-run validation (2026-12-18, Prompt F)

The live adapters were exercised against the real services at 3C 273 via
`scripts/live_validation.py` (results: LIVE_VALIDATION_REPORT.md). Recorded
follow-ups (adapters NOT patched this session, per E2):
- [ ] Gaia DR4: live query 400s - correct the gaiadr4.gaia_source table/ADQL column set.
- [ ] NED: live query 400s - correct the objdir ADQL/column set (endpoint URL confirmed: https://ned.ipac.caltech.edu/tap).
- [ ] SIMBAD: local SSL trust-store issue (CERTIFICATE_VERIFY_FAILED) - resolve CAs to exercise the adapter.
- [ ] MPC: get-orb HTTP 501 - correct the request form/endpoint; confirm the objectName/elements.MJD/covariance contract.
- [ ] 2MASS: real IRSA source table name still uncertain (no '2mass' table in the TAP_SCHEMA enumeration).
- [ ] AllWISE: switch the table to allwise_p3as_psd (discovered) and re-validate a MATCHED result.
- [ ] Snapshot/footprint header contracts + Gaia async TAP field names: still open.

How to run: `cd services/crossmatch && PYTHONPATH=src .venv/Scripts/python.exe scripts/live_validation.py`
(writes live-validation/crossmatch_live.txt; live network; respects the 3.2 rate budgets).

## Prompt G follow-up discovery (2026-12-18)

Second discovery round after the first-live-run (LIVE_VALIDATION_REPORT.md +
PHASE2_LIVE_CATALOG_SCOPE.md "Prompt G follow-up discovery"). Adapter fix applied
this session: AllWISE fallback default -> allwise_p3as_psd (confirmed real table).
Still open (recorded, not guessed - E2/E3):
- [ ] NED: objdir uses ra/dec/z (not redshift); the designation/otype column names
      are unconfirmed - fetch the full objdir schema, then fix the ADQL.
- [ ] Gaia: TAP_SCHEMA discovery returns 0 (503 transient); DR3-vs-DR4 + the
      gaia_source column set need a non-TAP_SCHEMA discovery path.
- [ ] 2MASS: the real IRSA source table name is uncertain (twomass schema = images;
      twoimp confirmed not a real table).
- [ ] MPC: the get-orb request form is unresolved (GET->400 JSON decode, POST->405).
- [ ] SIMBAD: SSL CERTIFICATE_VERIFY_FAILED - environment/CA issue; workaround
      certifi/SSL_CERT_FILE (the stdlib-only stance is preserved this session).

## Phase 1.5 resolutions (2026-12-18)

Focused discovery retry (>=2 query forms/catalog). RESOLVED + fixed: Gaia
(default `gaiadr3.gaia_source`), 2MASS (`fp_psc`), NED (`prefname`/
`prefphytype`/`z` + NED test mocks). STILL OPEN (recorded, not guessed):
- [ ] MPC: get-orb blocked - POST/PUT 405, GET 400 (JSON body), GET+body 500.
      Endpoint moved / contract undocumented; recorded verbatim.
- [ ] SIMBAD: SSL CERTIFICATE_VERIFY_FAILED - env/CA issue; SSL_CERT_FILE or
      certifi workaround (README). Adapter logic not at fault.
