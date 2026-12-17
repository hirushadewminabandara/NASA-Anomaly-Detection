# Phase 2 Exoplanet Scope — Tract 5 (exoplanet transit discovery track scaffold)

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Complete (standalone scaffold) |
| Scope | services/exoplanet/** (new package); parent §3.8 exoplanet track + §4.8 TransitCandidate schema |
| Authoritative spec | ASTRA_Implementation_Architecture.md §3.8 (algorithms/thresholds), §4.8 (schema), §4.1 (identity) |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / MUST NOT / SHOULD per RFC 2119 |

## 1. Scope and purpose

A standalone scaffold for the ASTRA **exoplanet transit discovery track**
(parent §3.8): retrieve/ingest MAST TESS/Kepler/K2 light-curve products,
preprocess them, run BLS + TLS transit searches, apply the §3.8 hard-vetting
suite (odd/even, secondary eclipse, V-shape, centroid shift, contamination),
score a fixture-backed vetting classifier, crossmatch the NASA Exoplanet
Archive / TESS EB catalog / TOI-KOI registries, and emit a `TransitCandidate`
in the §4.8 schema.

The package is **standalone** in this tract: it does NOT wire into
`services/persistence`, `services/crossmatch`, `services/triage`,
`services/web`, or `services/integration` (a future tract does that). It does
NOT import `services/persistence` (D9). The pipeline is deterministic and
fully offline (fixture-backed); the live MAST / live registry paths are
documented but never executed against the network in this tract.

**Out of scope (explicit):**

- Live MAST retrieval, live NASA Exoplanet Archive / TESS EB queries —
  fixtures only (D1, D7). First-live-run validation is human-only.
- ExoFOP upload — an account-authenticated web/bulk interface (§3.8 matrix);
  deferred to the live-run/reporting tract, never in the scaffold.
- ML classifier training — the vetting classifier is a fixture-backed
  deterministic scaffold (D6), same discipline as the anomaly module.
- Persistence wiring — the candidate is produced as dict/JSON (D9).
- Live TPF centroid computation — centroid vetting is fixture-backed; a
  missing TPF yields `CENTROID_UNAVAILABLE`, never a silent pass (§3.8
  failure containment).
- Per-transit S/N floor (PHASE1_EXIT_REVIEW theme 12 / B.4) — deferred with
  the classifier calibration; recorded in TODO.md.

## 2. Design decisions

### D1 — Fixture-backed vs. live

Tests use **synthetic light curves only** (committed static CSV fixtures,
seeded generation). The production MAST path
(`astroquery.mast.Observations` + `lightkurve`) is documented in
`mast_adapter.py` and the README but is **NOT executed live** in this tract;
the `astroquery` / `lightkurve` imports are guarded behind a documented
boundary (optional, never required at test time). First-live-run validation
is a human-only gate. No network at test time (R10).

### D2 — MAST product scope

TESS + Kepler/K2 light curves, target pixel files (TPFs), and DV products.
The column contract follows §3.8: `SAP_FLUX`, `PDCSAP_FLUX`, `TIMECORR`,
`QUALITY` (plus time, flux error, WCS/aperture metadata). Missing PDCSAP falls
back to SAP only with `photometry_source=SAP` and separate calibration; a
missing TPF yields `CENTROID_UNAVAILABLE`. The cloud-first path
(`Observations.enable_cloud_dataset(provider='AWS')`, `get_cloud_uris`, S3
range reads in `us-east-1`) is documented; a cloud failure falls back to MAST
with a `cloud_fallback_reason`, never a silent zero-filled product. Not tested
live.

### D3 — Preprocessing (parent §3.8 item 1)

Retain raw `time`, SAP/PDCSAP `flux`, `flux_error`, `TIMECORR`, `QUALITY`,
momentum-dump and scattered-light flags — **never silently zero-fill**
(§4.1: unknown values are null, never zero). Normalize **per sector**; flatten
with a window **≥ 5× the maximum trial duration**; remove outliers **only
outside candidate transit masks**; stitch sectors **without hiding offsets**
(per-sector offsets are retained and reported). Every transformation is
preserved in a **replayable** output. Outlier removal is **two-pass** (the
Tract 5 EB regression): the detection pass normalizes + flattens WITHOUT
clipping - no candidate mask exists yet and a deep eclipse MUST survive
detection - then the clip pass runs with the detected transit masks protecting
candidate points. `kept_indices` keeps raw columns and any caller-supplied
centroid series aligned with the cleaned light curve. Replay format: the scaffold writes
CSV/JSON replay artifacts (the production target is Parquet per §3.8/§4.4;
CSV/JSON is the documented offline choice — see TODO.md).

### D4 — BLS (parent §3.8 item 2)

Period grid from **0.5 d to `min(1000 d, baseline/2)`**; duration grid
**0.04–0.30 d adapted to cadence**. Robust **signal detection efficiency (SDE)
via median/MAD over the periodogram**. Initial gates: **SDE ≥ 7.0**,
**depth_snr ≥ 8**, **≥ 3 transits**, and **no quality-flag concentration**.
Two-transit long-period candidates may enter review but cannot be
auto-confirmed. Emitted: `period_days`, `epoch_bjd_tdb`, `depth_ppm`,
`duration_hours`, `transit_count`, `bls_depth_snr`, `bls_sde`,
`periodogram_uri`. The box model is unbinned (phase-sorted window sums) so
depth_snr reflects per-point stacking. The search fits **dips only**
(`depth = out_mean − in_mean > 0`): a box on a brightening is never a transit
candidate (the Tract 5 regression where `depth²` power ranked noise bumps
above dips). Ephemeris refinement is two-stage in period (coarse grid → ±1
frequency step → denser second stage) followed by a fine phase/duration
rescan around the best box, keeping epoch error at minutes on a 15-day
baseline (the coarse offset grid alone quantized the epoch to ~P/300).

### D5 — TLS (parent §3.8 item 3)

TLS runs on the **residual after each accepted BLS signal is masked**.
Corroboration gate **TLS SDE ≥ 7.1**. On disagreement with BLS, the pipeline
invokes **harmonic (1:1, 1:2, 2:1) + model comparison** rather than selecting
the "more desirable" answer. TLS uses a physical (trapezoidal) transit shape
where BLS uses a box model. The scaffold implements a **minimal
TLS-compatible check** (trapezoid-shape SDE on the same grid); the full
`transitleastsquares` package (Bayesian evidence, limb darkening) is a
documented boundary, not a dependency (D10/TODO.md).

### D6 — Vetting (parent §3.8 items 4–6)

- **Odd/even:** `Z_oe = |δ_odd − δ_even| / σ_Δ`. **Z_oe < 3 passes; 3–5
  requires review; > 5 rejects as EB-like.**
- **Secondary eclipse:** significance **> 5 rejects** as EB-like; clear
  V-shaped egress/ingress also triggers EB review.
- **Centroid:** in/out-of-transit and difference-image photocenters with
  **per-cadence covariance + systematic floors**. **Z_centroid < 3 passes;
  3–5 ambiguous; > 5 likely off-target/background EB** unless a detailed pixel
  model explains it. A centroid pass alone is insufficient.
- **Contamination:** Gaia neighborhood **≥ 60 arcsec for TESS** by default;
  flux-weighted neighbor contamination, background-EB feasibility,
  dilution-corrected depth. The 60″ neighborhood is context, not an automatic
  identity match.

### D7 — Vetting classifier scaffold (parent §3.8 item 7)

Fixture-backed, **no ML training** (same discipline as the anomaly module): a
deterministic scorer maps the vetting metrics to a disposition and
`P(PLANET_CANDIDATE)`. Labels: `PLANET_CANDIDATE`, `ECLIPSING_BINARY`,
`BACKGROUND_EB`, `STELLAR_VARIABILITY`, `INSTRUMENTAL` (plus the §4.8
`INCOMPLETE_EVIDENCE` / `UNKNOWN` dispositions for containment). Disposition
precedence (provisional, TODO.md): detection guard (a fit failing the
SDE / depth-SNR / transit-count gates abstains as `UNKNOWN` rather than
EB-classifying on meaningless vetting statistics) → quality
(`INSTRUMENTAL`) → centroid (`BACKGROUND_EB`, decisive regardless of
variability) → variability dominance (`STELLAR_VARIABILITY`: on a curve whose
out-of-transit scatter dominates the dip depth, the odd/even and secondary
statistics are unreliable) → secondary / odd-even (`ECLIPSING_BINARY`) →
planet. Automatic escalation requires **P(PLANET_CANDIDATE) ≥ 0.80 AND all
hard gates passed**; human confirmation remains mandatory regardless. Abstain reasons are
recorded per §3.8 item 8 containment. The score→probability mapping is a
provisional deterministic scaffold, not a calibrated model (TODO.md).

### D8 — Registry crossmatch (parent §3.8 registry likelihood + item 8)

NASA Exoplanet Archive + TESS EB catalog + TOI/KOI alias lookup —
**fixture-backed** in tests; live deferred. **Joint period/epoch/alias
likelihood** including **1:1, 1:2, 2:1 period harmonics**. Period agreement
uses `|P − P_registry| ≤ max(5 σ_P, 10⁻⁴ P_registry)` as the initial
retrieval tolerance (not proof). Tier boundaries **mirror crossmatch**
(parent-fixed, PHASE1_EXIT_REVIEW B.5): **Confirmed ≥ 0.995** (auto-close),
**Probable 0.90–0.995** (blocks new-discovery status), **Ambiguous
0.10–0.90**, **No-match < 0.10**. A **TOI/KOI match marks `REDISCOVERY`**,
never a new discovery.

### D9 — TransitCandidate schema (parent §4.8)

The emitted record matches the §4.8 `astra.transit-candidate.v1` synthetic
JSON **verbatim**: top-level `schema_version`, `candidate_id`,
`assertion_version`, `evidence_hash`, `replay_manifest_uri`, `status`; nested
`target` (target_id, tic_id, ra_icrs_deg, dec_icrs_deg,
position_uncertainty_arcsec, mission, sectors, author, cadence_seconds),
`search` (period_days, period_error_days, epoch_bjd_tdb, epoch_error_days,
depth_ppm, depth_error_ppm, duration_hours, duration_error_hours,
bls_depth_snr, bls_sde, tls_sde, transit_count, periodogram_uri,
folded_lightcurve_uri), `vetting` (disposition, planet_candidate_probability,
odd_even_depth_difference_ppm, odd_even_significance,
secondary_eclipse_significance, centroid_shift_significance, centroid_method,
centroid_manifest_uri, contamination_ratio, hard_gates_passed, model_version),
`registry` (confirmed_planet_match_posterior, tess_eb_match_posterior,
toi_koi_match, exoplanet_archive_query_manifest, tess_eb_query_manifest).
**No field is invented** (R11); every field appears in §4.8. `candidate_id`
is a deterministic UUIDv5 derivation (§4.1); `evidence_hash` is a SHA-256 over
the canonical candidate payload (this track is the producer, so it computes
the hash — unlike the persistence layer, which stores hashes it is given).

### D10 — Persistence NOT wired

The exoplanet candidate record is produced as a **dict/JSON**. Wiring into the
`services/persistence` repositories is a **future tract**. This package does
NOT import `services/persistence` (F5/R14).

### D11 — Offline test strategy

Synthetic light curves (deterministic seeded transit signals + noise);
injection–recovery on injected transit signals with known
(period, epoch, depth, duration); synthetic registry fixtures; **no network at
test time**. Committed fixtures and their expected dispositions through the
full chain: `transit_injected` (clean 1200-ppm box transit, 5 events →
`PLANET_CANDIDATE`), `flat_baseline` (noise only → `UNKNOWN`, gates fail),
`stellar_variability` (a shallow 1700-ppm dip on a 2800-ppm-scatter spotted
rotator - the hard case the classifier exists for → `STELLAR_VARIABILITY`,
variability dominates the dip), `eclipsing_binary` (20000-ppm primary +
6000-ppm secondary → `ECLIPSING_BINARY` via the secondary-eclipse gate; its
ephemeris is also an exact TESS-EB fixture match → registry posterior 0.999). `astroquery` / `lightkurve` / `transitleastsquares` are never
imported by the test suite. Dependencies: `numpy` + `PyYAML` (runtime),
`pytest` (dev) — pinned in pyproject.toml (R10 disclosure).

## 3. Algorithm → threshold map (parent §3.8)

| # | §3.8 item | Threshold / rule (parent-fixed) | Where enforced |
| --- | --- | --- | --- |
| 1 | Preprocessing | retain raw cols; normalize per sector; flatten window ≥ 5× max duration; outliers only outside masks; stitch w/o hiding offsets | preprocessing.py |
| 2 | BLS | period 0.5 d → min(1000 d, baseline/2); duration 0.04–0.30 d; SDE median/MAD; SDE ≥ 7.0, depth_snr ≥ 8, ≥ 3 transits, no quality concentration | bls.py |
| 3 | TLS | on BLS-masked residuals; SDE ≥ 7.1; disagreement → harmonic + model comparison | tls.py |
| 4 | Hard vetting (odd/even) | Z_oe < 3 pass, 3–5 review, > 5 reject; secondary eclipse > 5 reject; V-shape → EB review | vetting.py |
| 5 | Centroids/pixels | Z_centroid < 3 pass, 3–5 ambiguous, > 5 likely background EB; per-cadence covariance + floors | vetting.py |
| 6 | Contamination | Gaia ≥ 60″ (TESS); flux-weighted neighbor contamination; dilution-corrected depth | vetting.py |
| 7 | Vetting classifier | P(PLANET_CANDIDATE) ≥ 0.80 + all hard gates for auto-escalation; human confirmation mandatory | classifier.py |
| 8 | Unidentified rule | no Confirmed/Probable match; TOI/KOI → REDISCOVERY; gates + reviewer evidence-hash confirm | registry.py + pipeline.py |
| — | Registry likelihood | joint period/epoch/harmonic (1:1, 1:2, 2:1); \|P−P_reg\| ≤ max(5σ_P, 10⁻⁴P_reg); Confirmed 0.995 auto-close; Probable blocks new discovery | registry.py |

## 4. Boundaries (what this scaffold does NOT do)

- No live MAST / live registry / ExoFOP calls (fixtures only).
- No ML training (deterministic fixture-backed classifier).
- No persistence import or wiring (D9/D10).
- No sibling modification (crossmatch/triage/web/integration/ingest/anomaly/
  diffextract/persistence all read-only here).
- No invented TransitCandidate fields (§4.8 verbatim, R11).
- Provisional (non-parent-fixed) algorithmic constants — quality-concentration
  fraction, contamination-ratio flag, V-shape slope, classifier score mapping
  — are recorded in `services/exoplanet/TODO.md` as scaffold notes pending
  calibration, mirroring the crossmatch provisional-constants precedent. They
  are NOT presented as parent-fixed values.

## 5. References

- ASTRA_Implementation_Architecture.md §3.8 (modules + thresholds), §4.8
  (TransitCandidate schema), §4.1 (identity), §4.4 (Parquet LC tables).
- PHASE1_EXIT_REVIEW.md §4 (theme 3 candidate_id UUID; theme 12/B.4 per-transit
  S/N floor deferred; B.5 tier boundaries parent-fixed 0.10/0.90/0.995).
- PHASE2_PERSISTENCE_SCOPE.md (repository API — awareness only, no imports).