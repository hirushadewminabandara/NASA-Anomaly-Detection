# Reporting TODO — deferred items, provisional values, gaps (Phase 2 Tract 7)

Everything below is deliberately OUT of this scaffold tract, is a documented
provisional value, or is a parent-schema gap recorded rather than guessed
(E2/R13). Categories mirror the sibling services:
real parent-schema gap | deferred scope | provisional value (scaffold note).

## Real parent-schema gaps (recorded, not guessed)

- **`covariance_arcsec2` element order undefined (§4.5).** The 3-vector has
  no documented ordering; the scaffold assumes `[var_ra, cov_ra_dec,
  var_dec]` and derives the 1σ eigen-ellipse (major/minor = eigenvalue roots,
  position_angle_deg = major-axis eigenvector atan2 mod 180). The §4.6
  example ellipse (0.052/0.045/18.0) does not reproduce from the §4.5 example
  covariance under any single ordering — the anchor pins the scaffold's
  documented derivation. Parent must fix the ordering convention.
- **§9.1 package content vs §4.6 schema rows.** §9.1 requires the cross-match
  package content to carry posterior/tier, aliases, response hashes, and an
  Exoplanet block (periodograms, phase-folded transit, centroid plots); the
  §4.6 `catalog_crossmatches` row shape carries none of these keys and §4.6
  defines no exoplanet block. The scaffold follows §4.6 verbatim; the richer
  production package is a future tract (do NOT invent keys — E2).
- **Transit `catalog_crossmatches` mapping.** §4.8 carries registry
  posteriors/manifests, but the §4.6 `identity_result` vocabulary is not
  demonstrated for posteriors (example values: NO_MATCH_WITHIN_COVERAGE /
  NO_MATCH). Scaffold emits `[]` for transit sources rather than invent a
  tier-name mapping; the production mapping is a parent decision.
- **§4.7 `report_signoffs.signed_package_sha256` single column vs §4.6
  split.** §4.6 distinguishes the reviewer's `evidence_hash` signature from
  the PI's `package_sha256` signature; the §4.7 table has one hash column for
  all sign-off rows. The wiring tract must decide the column mapping (role
  discriminator vs per-role columns) — recorded here, not guessed.
- **`report_version` (§4.7 column) is not a §4.6 document field.** The report
  document identity inputs are candidate_id + assertion_version (the
  `report_id` UUIDv5 derivation); the wiring tract maps `report_version`.

## Provisional values (scaffold notes, pending calibration/decision)

- `report_id` derivation: UUIDv5(NAMESPACE_OID,
  `astra-reporting:report:v1:` + candidate_id + `:v` + assertion_version) —
  the §4.1 pattern; the §4.6 example's v7-shaped value is not reproducible
  from document fields and is not used.
- VOEvent `ivorn` authority: configured fixture placeholder
  (`ivo://astra.example.fixture`); a registered IVOA authority is required
  for production (§9.4). `role=TEST` until production approval (§9.4).
- VOEvent `Who/DateTime` derived from `discovery.first_detection_mjd_tdb`
  (deterministic); production may carry the true observation time.
- Export URIs are `file://` URIs of the written artifacts (included in the
  package hash); production uses immutable object-store URIs (§4.1/§9.4).
- `recommended_followup` is empty at build time (narrative supplied at
  review; §4.6 example rows are narrative text). Config/PI input path is a
  future tract.
- PDF: single page, 100-char line truncation, no /CreationDate (determinism);
  production is §9.4 Playwright/Chromium rendering of the same package view.
- Naming allocation: fixture/in-memory (no persistence, D10); production is
  a transactional sequence + unique constraint (§9.2). External-registry
  collision checks (TNS/NED/SIMBAD/NASA Exoplanet Archive/ExoFOP/MPC) are
  represented by the fixture stub; live checks deferred.

## Deferred scope (future tracts)

- **Persistence wiring** — the natural next tract (D10): the state machine
  maps onto the §4.7 `reports` / `report_signoffs` repositories (Tract 6);
  state names already match the `reports.state` text.
- **Real registry submission** — TNS / ExoFOP / NASA Exoplanet Archive are
  human-only (D11); the submission-package export (JSON + VOEvent + PDF +
  manifest with content hashes) is the handoff point.
- **ExoFOP flat package** — tar/zip + pipe-delimited descriptor, data tag,
  proprietary-period field, verify option (§9.4); deferred with the
  live-submission tract.
- **Auditor-grade signing** — cryptographic signing of the package/evidence
  hashes (KMS-held key, WORM audit chain); the scaffold records subjects,
  hashes, statements, timestamps only.
- **Transit-specific VOEvent params** — period/epoch/depth ParameterGroup
  once a parent vocabulary exists (D9/TODO above).
- **Photometry population** — §4.5 carries no photometry rows; the report
  emits `[]`. Production population from evidence products (diffextract
  cutouts/forced photometry) is a future tract; the §4.6 row shapes (detection
  + NON_DETECTION upper limit) are pinned by unit tests.
- **Multi-page PDF rendering** — long reports truncate at one page
  (scaffold-grade); production renders all pages (§9.4).
- **VOEvent XSD validation** — minimal structural check only (required
  elements + namespace + parse round-trip); full schema validation deferred
  (no schema dependency in this tract).