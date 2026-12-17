# Parent Schema Amendment Proposal

**Purpose.** Propose exact text amendments to `ASTRA_Implementation_Architecture.md`
for the reporting parent-schema gaps (COMPLETION_STATUS §6 item 10) plus the
remaining accumulated gaps recorded across the service TODO ledgers. **This is a
proposal only — `ASTRA_Implementation_Architecture.md` is NOT edited here** (it
is a frozen authoritative doc). Each amendment cites the current text, proposes
the change, gives rationale + risk, and carries an approval checkbox.

**Method / honesty rule.** Current-text references are quoted from the committed
architecture doc (line numbers cited). No value is invented: where the scaffold
made a documented assumption to stay unblocked, that assumption is stated as the
proposed convention, not presented as already-spec'd.

---

## Amendment A1 — §4.5 `covariance_arcsec2` element ordering

- **Current text:** §4.5 candidate-record example, line 980:
  `"covariance_arcsec2": [0.0025, 0.0002, 0.0021]` — a 3-vector with **no
  documented element ordering**. The §4.6 example eigen-ellipse
  (0.052 / 0.045 / 18.0) does not reproduce from this covariance under any
  single ordering (`services/reporting/TODO.md`, gap 1).
- **Proposed change:** Add a convention sentence after the §4.5 covariance
  field: *"`covariance_arcsec2` is ordered `[var_ra, cov_ra_dec, var_dec]`
  (arcsec²). The 1σ eigen-ellipse is derived from the symmetric matrix
  `[[var_ra, cov_ra_dec], [cov_ra_dec, var_dec]]`: semi-major/minor = the
  eigenvalue roots' square roots, `position_angle_deg` = the major-axis
  eigenvector's atan2 mod 180. The §4.6 example ellipse is regenerated from the
  §4.5 covariance under this convention."*
- **Rationale:** Makes the ellipse reproducible and resolves the §4.5/§4.6
  mismatch. The scaffold already assumes `[var_ra, cov_ra_dec, var_dec]`
  (`services/reporting/TODO.md`), so this ratifies the documented assumption
  rather than introducing a new one.
- **Risk:** Low — documentation clarification; no data migration if the scaffold
  ordering is ratified. If a different ordering is chosen, downstream ellipse
  derivation changes.
- **Approved:** ☐ Yes ☐ No ☐ Amend → ___

## Amendment A2 — §9.1 package content vs §4.6 row shapes

- **Current text:** §9.1 "Cross-match" row requires *"...hypothesis,
  **posterior/tier, aliases and response hash**; confirmed-planet and TESS-EB
  evidence where applicable"* and the §9.1 "Exoplanet" row requires periodograms,
  phase-folded transit, centroid plots, etc. But the §4.6 `catalog_crossmatches`
  rows (lines 1156–1165) carry only `catalog / release / query_manifest_uri /
  identity_result / hypothesis` — **no posterior/tier, aliases, or response-hash
  keys**, and §4.6 defines **no exoplanet block** (`services/reporting/TODO.md`,
  gap 2). The scaffold follows §4.6 verbatim.
- **Proposed change:** (a) Extend the §4.6 `catalog_crossmatches` row with
  optional keys `posterior_tier`, `aliases`, `response_hash`; (b) add an
  `exoplanet` block to §4.6 (or an explicit cross-reference making §9.1's
  Exoplanet components normative for the package), with the period/epoch/depth/
  duration/SNR + odd/even/centroid + contamination fields.
- **Rationale:** §9.1's production package requires content §4.6's example does
  not carry; without the amendment the richer package cannot be schema-validated.
- **Risk:** Medium — schema extension; keep new keys optional for backward
  compatibility with existing §4.6 examples.
- **Approved:** ☐ Yes ☐ No ☐ Amend → ___

## Amendment A3 — transit `catalog_crossmatches` vocabulary for registry posteriors

- **Current text:** §4.8 carries registry posteriors/manifests, but the §4.6
  `identity_result` vocabulary is demonstrated only as `NO_MATCH_WITHIN_COVERAGE`
  / `NO_MATCH` (lines 1160, 1165) — **no vocabulary for registry posteriors**.
  The scaffold emits `[]` for transit sources rather than invent a tier-name
  mapping (`services/reporting/TODO.md`, gap 3).
- **Proposed change:** Define the `identity_result` (or a new
  `registry_posterior_tier`) vocabulary for transit/registry matches — e.g.
  ratify reuse of the confirmed/probable/ambiguous tiers, or specify a distinct
  posterior vocabulary — and document how §4.8 registry posteriors map onto §4.6
  `catalog_crossmatches` rows.
- **Rationale:** Transit sources must express registry posteriors without the
  scaffold guessing a mapping.
- **Risk:** Medium — a vocabulary decision with downstream validator impact.
- **Approved:** ☐ Yes ☐ No ☐ Amend → ___

## Amendment A4 — §4.7 `report_signoffs` single hash column vs §4.6 split

- **Current text:** §4.7 `report_signoffs` has **one** hash column for all
  sign-off rows: `signed_package_sha256 char(64) NOT NULL` (line 1311). But §4.6
  distinguishes the reviewer's `reviewer_signed_evidence_hash` (line 1183) from
  the PI's `pi_signed_package_sha256` (line 1185) — two distinct signatures
  (`services/reporting/TODO.md`, gap 4).
- **Proposed change:** Add a `signoff_role` discriminator column (values
  `REVIEWER` / `PI`) to `report_signoffs`, **or** split into
  `signed_evidence_hash` (reviewer) + `signed_package_sha256` (PI) with
  role-specific constraints; document the §4.6 → §4.7 mapping either way.
- **Rationale:** Two distinct signatures (reviewer evidence-hash, PI
  package-hash) must be representable in the relational store.
- **Risk:** Medium — table change; requires a migration path for any existing
  rows.
- **Approved:** ☐ Yes ☐ No ☐ Amend → ___

## Amendment A5 — `report_version` (§4.7 column) is not a §4.6 field

- **Current text:** §4.7 `reports` has `report_version integer NOT NULL`
  (line 1292) + `UNIQUE (candidate_id, report_version)` (line 1303). The §4.6
  document carries **no** `report_version` field; the report identity inputs are
  `candidate_id` + `assertion_version` (the `report_id` UUIDv5 derivation —
  `services/reporting/TODO.md`, gap 5).
- **Proposed change:** Document that `report_version` **is** the §4.6
  `assertion_version` (and specify the mapping in the wiring tract), **or** add
  an explicit `report_version` to the §4.6 identity block.
- **Rationale:** §4.7 has the column but no §4.6 document field feeds it; the
  mapping is currently undefined.
- **Risk:** Low — documentation/clarification.
- **Approved:** ☐ Yes ☐ No ☐ Amend → ___

---

## A6 — Remaining accumulated gaps (listed with sources)

The reporting gaps above are the §6-item-10 set. The other services recorded
additional real parent-schema gaps (0 invented-field workarounds in every case).
Counts are from `PHASE1_VALIDATION_REPORT.md` §8; **the authoritative detail is
in each cited TODO.md** (not reproduced here to avoid drift):

| Source TODO | Real gaps | Representative items (see the file for the full list) |
|---|---|---|
| `services/web/TODO.md` | 10 (+18 deferred) | web/BFF field-shape gaps vs §4.5/§4.6; `provisional_classification` abstention surfacing |
| `services/diffextract/TODO.md` | 6 (+16 deferred) | undefined UUIDv5 namespace `d01023d8-8e95-51d2-9ded-a12ec1a6785e`; SFFT/ZOGY unimplemented; distortion-aware registration; PSF width bounds; §4.3→§4.4 field mapping; `ingested_at_ms` REQUIRED but unknowable at scaffold time |
| `services/integration/TODO.md` | 13 (+12 deferred) | bridge/contract gaps; gap-8 provisional classifier deferred; pinned-hash/UUID derivation notes |
| `services/triage/TODO.md` | 5 (+9 deferred) | C/R/U/F/E absent from §4.5; `known_but_anomalous`; `crowded_field_ambiguity`; artifact-closure threshold; penalty magnitudes |
| `services/anomaly/TODO.md` | 11 (+8 deferred) | per-score uncertainty; `conformal_set` for real_probability; `embedding_reference_uri` + neighbors; feature_hash/model_versions/config_hash; `priority_inputs`; local-density provenance; CORRUPT_TENSOR feature_hash exception; score-combination rule |
| `services/ingest/rapid_replay_adapter/TODO.md` | 7 | schema/contract gaps vs the ingest spec |
| `services/crossmatch/TODO.md` | 4 provisional constants | q/n + prior calibration items (also in the calibration sign-off package) |

**Proposal for A6:** rather than amend the parent doc per-item here, route each
service's gap list to a parent-doc revision cycle, prioritizing the gaps that
block the reporting package (A1–A5) first, then the diffextract UUIDv5 namespace
and §4.3→§4.4 mapping (which block evidence provenance), then the rest. Each
amendment follows the A1–A5 template (current text → proposed change →
rationale → risk → approval checkbox).

- **A6 Approved (route to parent revision cycle):** ☐ Yes ☐ No ☐ Amend → ___

---

## Consolidated sign-off block

| Field | Value |
|---|---|
| Reviewer (parent-doc owner) | __________ |
| Role | __________ |
| Date | __________ |
| Amendments approved (A1–A6) | ____ |
| Amendments rejected / requiring change | ____ |

**Statement:** "I have reviewed amendments A1–A6 above against the current
`ASTRA_Implementation_Architecture.md` text and approve / reject / amend each as
marked. `ASTRA_Implementation_Architecture.md` was NOT modified in producing
this proposal."

*Reference: `services/reporting/TODO.md` (the 5 reporting gaps, verbatim);
`PHASE1_VALIDATION_REPORT.md` §8 (per-service gap counts); each cited
`services/*/TODO.md` for the accumulated-gap detail.*