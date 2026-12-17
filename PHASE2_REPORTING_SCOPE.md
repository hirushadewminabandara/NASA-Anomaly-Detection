# Phase 2 Reporting Scope — Tract 7 (discovery report, export, and naming tool scaffold)

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Complete (standalone scaffold) |
| Scope | services/reporting/** (new package); parent §4.6 report schema + §9 reporting/naming workflow |
| Authoritative spec | ASTRA_Implementation_Architecture.md §4.6 (report schema), §9.1–9.4 (workflow), §2.6 (human gate → report), §2.9 (state machines), §4.5 (candidate record), §4.7 (reports/report_signoffs), §4.8 (transit candidate — optional input) |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / MUST NOT / SHOULD per RFC 2119 |

## 1. Scope and purpose

A standalone scaffold for the ASTRA **discovery-report, export, and naming**
layer (parent §9): the §4.6 discovery-report model (verbatim schema), the
Appendix B.3 canonical JSON representation with `package_sha256`, the JSON /
VOEvent 2.0 / minimal-PDF exports, the §9.2 internal-designation naming tool
with collision check, the §2.9/§9.3 report state machine, and the §9.3
two-step sign-off discipline (reviewer signs the current `evidence_hash`,
PI signs the current `package_sha256`; BOTH are required before APPROVED).

The package is **standalone** in this tract: it does NOT import
`services/persistence` (the `reports` / `report_signoffs` repositories exist
from Tract 6 but wiring is a future tract, D10), and it performs **no real
registry submission** (TNS / ExoFOP / NASA Exoplanet Archive are human-only,
D11). Fully offline: fixture-backed candidates, a fixture registry stub for
the naming collision check, and a simulated (fixture-backed) submission
adapter. No network at test time.

**Out of scope (explicit):**

- Persistence wiring — the report state machine is modeled in-memory only
  (D10); the §4.7 `reports` / `report_signoffs` mapping decision is recorded
  in TODO.md.
- Real registry submission (TNS AT designation, ExoFOP upload, NASA
  Exoplanet Archive) — human-only (§9.2, D11); the scaffold builds the
  payload and simulates acknowledgement semantics only.
- Registered IVOA authority for the VOEvent `ivorn` — a configured fixture
  value is used; production registration is deferred (D4, TODO.md).
- Production PDF rendering — §9.4 targets server-side Playwright/Chromium
  rendering of the same package view; the scaffold emits a minimal valid PDF
  (presentation, not the source of truth) with a pure-Python writer (D5).
- ExoFOP flat-package generation (tar/zip + pipe-delimited descriptor, §9.4)
  — deferred with the live-submission tract.
- Transit-specific report content (periodograms, phase-folded transit,
  centroid plots per the §9.1 Exoplanet package row) — §4.6 defines no
  exoplanet block; recorded in TODO.md rather than invented (E2).
- Auditor-grade signing keys / KMS — the scaffold records sign-off subjects,
  hashes, statements, and timestamps; cryptographic signing of the package
  hash is a future tract.

## 2. Design decisions

### D1 — Scope

Discovery-report model (§4.6 YAML shape verbatim) + canonical JSON export +
VOEvent 2.0 export + minimal PDF export + naming tool + report state machine
+ two-step sign-off discipline. Fixture-backed; no network.

### D2 — Report schema (§4.6 verbatim)

The `Report` model mirrors the §4.6 `astra.discovery-report.v1` YAML example
exactly: top-level `schema_version, report_id, status, candidate_id,
assertion_version, evidence_hash, package_sha256, identifiers{internal_
designation, registry_object_id, official_designation, report_correlation_id},
report_type, discovery{first_detection_mjd_tdb, observatory, instrument,
observer_program, discovery_or_rediscovery}, position{frame, ra_deg, dec_deg,
uncertainty_ellipse_arcsec{major, minor, position_angle_deg}}, photometry[],
spectra[], catalog_crossmatches[], machine_analysis{real_probability,
anomaly_score, provisional_class, model_versions{real_bogus, anomaly,
classifier}}, recommended_followup[], provenance{replay_manifest_uri,
audit_root}, sign_off{reviewer, reviewer_signed_evidence_hash, pi_approver,
pi_signed_package_sha256}, exports{json_uri, voevent_uri, pdf_uri},
registry_submission{state, submitted_at, acknowledged_at, receipt_uri}`.
**No field is invented** (R13): every emitted key appears in §4.6. The JSON
representation mirrors the YAML structure exactly; type coercions: hashes are
64-char lowercase hex, times inside the report document keep their parent
forms (MJD TDB floats for `first_detection_mjd_tdb` / photometry `mjd_tdb`;
no ISO conversion inside the document), sign-off sidecar records (D8) carry
ISO-8601 UTC timestamps and are NOT part of the report document. Heterogeneous
photometry rows follow the §4.6 example convention: detection rows carry
`flux_njy/flux_error_njy/mag_ab/mag_error_ab/bandpass_version/exposure_id`
and omit `limiting_flux_njy_5sigma/measurement_status`; upper-limit rows carry
an explicit `flux_njy: null` + `limiting_flux_njy_5sigma` +
`measurement_status: NON_DETECTION` and omit the measurement keys (omit, not
zero-fill — §4.1). The §4.5 candidate record carries no photometry rows, so
a report built from it emits `photometry: []` (the row shapes are pinned by
unit tests constructed directly from the §4.6 example; production population
from evidence products is a future tract).

### D3 — Canonical JSON + package_sha256 (Appendix B.3)

`canonical.py` reimplements the Appendix B.3 rules self-contained (stdlib
only, mirroring the services/persistence precedent — no cross-service
runtime dependency): every finite number serialized with **12 significant
decimal digits (provisional)**, rounded ROUND_HALF_EVEN; negative zero
normalizes to `0.0`; NaN/Infinity are invalid inputs (`CanonicalizationError`);
object keys sorted lexicographically; strings UTF-8 NFC; array order
preserved; compact separators. `package_sha256` = SHA-256 of the UTF-8 canonical JSON bytes of the report document with three classes of field nulled: (1) `package_sha256` itself (a hash cannot include its own value — finalize → recompute would be circular); (2) the PI signature fields (`sign_off.pi_approver`, `sign_off.pi_signed_package_sha256`) — the PI cannot sign a hash that includes their own signature; (3) `status` — workflow state, not package content: the state machine mutates status across the sign-off chain (REVIEWER_SIGNED → PI_SIGNED → APPROVED), so including it would make the hash the PI signs stale the moment they sign; excluding it makes the package hash **invariant across the whole approval chain** (the hash signed at REVIEWER_SIGNED is still the approved-package hash at APPROVED, §9.3.4). Reviewer sign-off fields ARE inside the package (the reviewer signs the candidate's `evidence_hash` before the package hash exists, §2.6 order). Reproducible:
same report state → same `package_sha256`; any package-content field change → different
hash. Derived floats (uncertainty ellipse, MJD conversion) are rounded to
canonical precision at build time so the JSON round-trip is identity-stable.

### D4 — VOEvent 2.0 export

Minimal valid VOEvent 2.0 XML built with stdlib `xml.etree.ElementTree`
(**no lxml dependency**): root `voe:VOEvent` (namespace
`http://www.ivoa.net/xml/VOEvent/v2.0`) with `ivorn` =
`ivo://<authority>/VOEvent/<report_id>` and `role="TEST"` (§9.4: configured
IVOA authority, role=test until production approval; the fixture authority is
a configured placeholder — registration deferred, TODO.md). Groups: `Who`
(`DateTime` derived deterministically from `discovery.first_detection_mjd_tdb`
— never wall-clock, so exports are reproducible), `What`, `WhereWhen`, `How`,
`Why`, `Citations`, `Params` (report fields: candidate_id, evidence_hash,
package_sha256, internal_designation, report_type, position), and `Group`
(references to the report fields per §9.4). Transit case (D9): the same
minimal VOEvent — §4.6/§9.4 define no transit-specific ParameterGroup
vocabulary, so none is invented; transit-specific params are TODO.md.
Validation is a minimal structural check (required elements + namespace +
parse round-trip); full XSD validation is deferred (no schema dependency in
this tract).

### D5 — PDF export (tool choice: pure-Python minimal writer)

**Approach A recorded**: a pure-Python minimal PDF writer (no reportlab /
fpdf2 — they are heavy dependencies for a scaffold-grade artifact; §9.4's
production target is server-side Playwright/Chromium rendering anyway). The
writer emits `%PDF-1.4`, one US-Letter page (612×792 pt, config), Helvetica
+ Helvetica-Bold, an uncompressed content stream (report narrative: title,
status, identifiers, hashes, position, machine analysis, sign-off state), a
correct byte-offset xref table, trailer, and `startxref` — structurally valid
(magic bytes, xref offsets verified by parsing, EOF marker). Deterministic:
no `/CreationDate` or other wall-clock field. The PDF is a **presentation,
not the source of truth** (§9.4). No binary PDF fixture is committed; tests
generate PDFs in `tmp_path` (R9/AC10).

### D6 — Naming tool (§9.2)

Provisional internal designation `ASTRA-YYYY-NNNNNN` (year + 6-digit
sequence; the width is a **minimum, not a cap** — longer sequences validate).
Allocation is deterministic given the fixture stub state: next sequence =
max(existing sequence for the year) + 1. Collision check against the fixture
registry stub (`existing_designations.json`, representing the configured
TNS/NED/SIMBAD/NASA Exoplanet Archive/ExoFOP/MPC records checked with current
evidence per §9.2): an explicit designation request that already exists raises
`NamingCollisionError` carrying the matching records + posteriors (§9.2:
"collisions return matches and posteriors; they are not silently
overwritten"). `registry_object_id` and `official_designation` remain null
until the real registry returns them (human-only submission, D11). ASTRA does
not invent a planet name or convert a model label into an official name
(§9.2); exoplanet target identifiers (tic_id/kic_id/epic_id/TOI/KOI/ExoFOP)
remain separate. **Allocation boundary:** production allocates transactionally
with a database sequence + unique constraint (§9.2); this scaffold has no
persistence (D10), so allocation is fixture/in-memory only — documented, not
simulated as persistent.

### D7 — Report state machine (§2.9 + §9.3)

States: `DRAFT, REVIEWER_SIGNED, PI_SIGNED, APPROVED, SUBMITTING,
ACKNOWLEDGED, FAILED, UNKNOWN, NEEDS_REREVIEW`. Legal transitions:

- `DRAFT → REVIEWER_SIGNED` — reviewer signs the current `evidence_hash`.
- `REVIEWER_SIGNED → PI_SIGNED` — PI signs the current `package_sha256`.
- `PI_SIGNED → APPROVED` — both sign-offs present AND the reviewer's
  evidence hash matches the candidate's current `evidence_hash` (§9.3.4).
- `APPROVED → SUBMITTING` — requires complete, fresh sign-offs.
- `SUBMITTING → ACKNOWLEDGED` — authoritative external receipt (§2.9
  invariant: ACKNOWLEDGED requires an authoritative receipt).
- `SUBMITTING → FAILED` — definitive failure.
- `SUBMITTING → UNKNOWN` — ambiguous response; **reconcile first** (§2.6).
- `FAILED → APPROVED` — corrected package AND renewed approval (a fresh PI
  sign-off for the current `package_sha256`; the reviewer sign-off must
  still be fresh).
- `UNKNOWN → ACKNOWLEDGED` — receipt found by reconciliation (correlation
  ID / internal designation / target-data-tag / filename, §9.3.6, §9.4).
- `UNKNOWN → APPROVED` — proven not submitted; retry approved (fresh approval
  required; never a blind duplicate submission, §2.6).
- `REVIEWER_SIGNED / PI_SIGNED / APPROVED → NEEDS_REREVIEW` — the evidence
  hash changed after signing (stale sign-off; mirrors the §2.9 candidate-side
  `IN_REVIEW → NEEDS_REREVIEW` edge and §3.7-rule-6 re-review discipline).
- `NEEDS_REREVIEW → REVIEWER_SIGNED` — current evidence accepted, re-signed.
- `NEEDS_REREVIEW → DRAFT` — the report was edited (any edit creates a new
  package hash and invalidates earlier sign-off, §9.3.3).
- `ACKNOWLEDGED` is terminal.

Invalid transitions raise `InvalidTransitionError`. Edits to
evidence-hash-affecting fields after REVIEWER_SIGNED/PI_SIGNED reset the state
to DRAFT (D7 task rule). The submission adapter is fixture-backed (simulated
acknowledgement / failure / ambiguity); reconciliation is modeled explicitly
(`reconcile_unknown`) — no network.

### D8 — Sign-off record (§4.7-aware, §4.6-conformant)

Two record types (sidecars, NOT part of the report document — the §4.6
`sign_off` block holds exactly the four document fields):
`ReviewerSignOff{signer_subject, signer_role="reviewer",
signed_evidence_hash, statement, signed_at}` and
`PiSignOff{signer_subject, signer_role="pi", signed_package_sha256,
statement, signed_at}` — mirroring the §4.7 `report_signoffs` columns
(`signer_subject, signer_role, signed_package_sha256, statement, signed_at`).
**Two-step discipline:** BOTH sign-offs are required before APPROVED. The
reviewer signs the candidate's current `evidence_hash`; the PI signs the
current canonical `package_sha256`. Stale detection: a reviewer signature on
an evidence hash that no longer matches → `StaleSignOffError` (and the state
→ `NEEDS_REREVIEW` when the report was already signed); a PI signature on a
superseded package hash → `StaleSignOffError`. `signed_at` defaults to wall
clock (injectable for deterministic tests); because sidecars are outside the
document, statements/timestamps never perturb `package_sha256`. **§4.7
mapping note (TODO.md):** the `report_signoffs` table has a single
`signed_package_sha256` column, while §4.6 distinguishes the reviewer's
evidence hash from the PI's package hash — the wiring tract must decide the
column mapping (role discriminator vs. per-role columns); recorded, not
guessed (E2).

### D9 — Export boundaries

- **JSON:** the full report as canonical UTF-8 JSON (§9.4: schema-validated
  canonical JSON, all report fields, links to immutable products); round-trip
  back into the `Report` model is identity-stable for reports whose floats
  carry ≤ 12 significant digits (guaranteed by build-time canonical rounding
  of derived values; fixture values comply).
- **VOEvent:** transient-style, works for both transient and transit
  candidates (D4); no transit-specific ParameterGroup is invented.
- **PDF:** the report rendered (narrative lines: title, status, identifiers,
  hashes, position, machine analysis, sign-off state).
- All exports are **deterministic given the same report content** (no
  wall-clock fields anywhere). Export URIs recorded in `exports` are the
  `file://` URIs of the written artifacts (included in the package hash —
  production uses immutable object-store URIs per §4.1/§9.4; documented).

### D10 — Persistence NOT wired

The repository API exists (Tract 6, `reports` + `report_signoffs` tables) but
this package does NOT import `services/persistence`; the report state machine
is modeled in-memory only. Wiring the state machine to the repositories is
the natural next tract (state names are chosen to match the §4.7
`reports.state` text; the sign-off column mapping is a TODO.md decision).

### D11 — Real registry submission NOT in this tract

TNS / ExoFOP / NASA Exoplanet Archive submissions are human-only (§9.2). The
report layer builds the submission payload (exact approved package +
correlation ID, §2.6) and a fixture-backed simulated adapter demonstrates the
`ACKNOWLEDGED / FAILED / UNKNOWN` + reconciliation semantics; it never
submits. The **submission package export** (JSON + VOEvent + PDF + manifest
with content hashes) is the handoff point to the human/production path.
Sandbox-by-default per §9.3.5 (production needs a separate
`reporting:production` scope — future tract).

## 3. Source → report field map (§4.5 / §4.8 → §4.6)

| §4.6 field | transient source (§4.5) | transit source (§4.8) |
| --- | --- | --- |
| candidate_id | candidate_id | candidate_id |
| assertion_version | assertion_version | assertion_version |
| evidence_hash | evidence.evidence_hash | evidence_hash (top level) |
| identifiers.internal_designation | internal_designation | not in §4.8 → build parameter (null placeholder default) |
| identifiers.report_correlation_id | lower(designation) + "-v" + assertion_version | same when a designation is supplied; null otherwise |
| identifiers.registry_object_id / official_designation | null (registry returns them, human-only) | null |
| report_type | DISCOVERY_CANDIDATE (config default; the only §4.6 value) | DISCOVERY_CANDIDATE (documented — no exoplanet report_type exists in §4.6; TODO.md) |
| discovery.first_detection_mjd_tdb | position.epoch_mjd_tdb | epoch_bjd_tdb − 2400000.5 (BJD_TDB → MJD_TDB) |
| discovery.observatory | config default (report-level metadata) | target.mission (mission string doubles as observatory identity) |
| discovery.instrument / observer_program | config defaults | null placeholder (not in §4.8) |
| discovery.discovery_or_rediscovery | UNRESOLVED_PENDING_REGISTRY_CHECK | UNRESOLVED_PENDING_REGISTRY_CHECK, or REDISCOVERY when registry.toi_koi_match (Tract 5 D8 / §9.2) |
| position.ra_deg / dec_deg | position.ra_icrs_deg / dec_icrs_deg | target.ra_icrs_deg / dec_icrs_deg |
| position.uncertainty_ellipse_arcsec | 1σ eigen-decomposition of covariance_arcsec2 (assumed [var_ra, cov, var_dec] — ordering undocumented, TODO.md) | circular: major = minor = position_uncertainty_arcsec, PA 0.0 |
| photometry / spectra | [] (§4.5 carries no photometry rows) | [] (§4.8 carries none) |
| catalog_crossmatches | crossmatch.catalog_results rows: identity_result ← identity_tier when present else status; catalog/release/query_manifest_uri/hypothesis carried when present; object_name omitted when absent | [] — §4.6 identity_result vocabulary is not demonstrated for registry posteriors; recorded in TODO.md rather than invented (E2) |
| machine_analysis.real_probability / anomaly_score | scores.real_probability / anomaly_score | null placeholders (the transit track has no real/bogus semantics; planet_candidate_probability stays in the §4.8 record) |
| machine_analysis.provisional_class | provisional_classification.label | vetting.disposition |
| machine_analysis.model_versions | provenance.model_versions {real_bogus, anomaly, classifier} (ood omitted per the §4.6 3-key shape) | {classifier: vetting.model_version} (real_bogus/anomaly omitted — not provided) |
| recommended_followup | [] (config/PI-supplied; §4.6 example rows are narrative) | [] |
| provenance.replay_manifest_uri | evidence.replay_manifest_uri | replay_manifest_uri |
| provenance.audit_root | null placeholder (no audit store in the scaffold; TODO.md) | null placeholder |
| sign_off / exports / registry_submission | DRAFT: nulls / NOT_SUBMITTED | same |

`report_id` = deterministic UUIDv5(NAMESPACE_OID,
`astra-reporting:report:v1:` + candidate_id + `:v` + assertion_version) —
the §4.1 derivation pattern; the §4.6 example's v7-shaped value is not
reproducible from document fields and is not used. `report_version` (§4.7
column) is not a §4.6 document field; the wiring tract maps it (TODO.md).

## 4. Boundaries (what this scaffold does NOT do)

- No real registry submission / TNS / ExoFOP / Archive calls (D11).
- No persistence import or wiring (D10).
- No invented report fields (§4.6 verbatim, R13); gaps recorded in TODO.md.
- No wall-clock values inside any export (deterministic bytes, D9).
- No sibling modification (all services + root docs read-only here).
- No committed binary PDF fixtures (D5/R9).

## 5. References

- ASTRA_Implementation_Architecture.md §4.6 (report schema), §9.1–9.4
  (package content, naming, sign-off, export/reconciliation), §2.6 (human
  gate sequence), §2.9 (state machines), §4.5 (candidate record), §4.7
  (reports/report_signoffs), §4.8 (transit candidate), §4.1 (identity,
  null-never-zero).
- PHASE1_SPECIFICATION.md Appendix B.3 (canonical-JSON rules — binding).
- PHASE1_EXIT_REVIEW.md B.5 (tier boundaries parent-fixed 0.10/0.90/0.995).
- PHASE2_PERSISTENCE_SCOPE.md (reports/report_signoffs repositories —
  awareness only, no imports; canonicalizer-reimplementation precedent D7).
- PHASE2_EXOPLANET_SCOPE.md (transit candidate schema shape — optional
  report input).