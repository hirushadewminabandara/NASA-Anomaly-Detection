# Phase 2 FITS Bridge Scope — adapter → diffextract

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-16 |
| Status | Draft for review - scope note only; implementation is the next engineering session |
| Working copy | E:\AI PROJECT\NASA |
| Source | PHASE1_EXIT_REVIEW.md §4 theme 11 / integration TODO gap-12; parent §3.4/§3.5/§4.1 |

## 1. Problem

The `rapid_replay_adapter` currently produces **normalized alert JSON only**.
Its README scope: reads `.json`/`.jsonl` replay packets, validates the
synthetic native packet with Pydantic, normalizes to the verbatim parent
`astra.alert.normalized.v1.avsc` contract, produces deterministic
`triggering_detection_id` / `idempotency_key`, quarantines the four poison
classes, persists an atomic JSON checkpoint with resume, and ships a
full-jitter retry decorator. Its fixture tree contains **5 JSON files**
(`valid_alert`, `malformed_json`, `missing_product`, `missing_required_field`,
`unknown_schema_version`) and **zero `.fits` files** (verified 2026-12-16;
the parent §4.1 rule "Large pixels remain in object storage; Avro carries
authorized references and hashes" is respected - the normalized envelope
references products, it does not carry pixels).

Diffextract, by contrast, consumes **in-memory pixels** via `ExposureInput`
(`services/diffextract/src/diffextract/models.py`): `exposure_id`, `data`
(pixels), `variance` (required), `wcs`/`wcs_error`, `mjd_tdb`, `exptime`,
`filter_id`, `bandpass_version`, `survey`, optional `saturation_level_adu`,
`psf_sigma_pix`, `mask`. Its input adapter
(`services/diffextract/src/diffextract/adapters/fixture_images.py`) provides
`load_exposure(path)` (one FITS file -> `ExposureInput`, uniform effective
variance from the header `NOISEADU` per the §3.5 point 2 effective-covariance
approximation) and `load_reference_stack(directory, pattern)` (every FITS in
a directory, sorted, as a stack).

**Consequence:** the integration chain starts at diffextract (using its own
synthetic FITS fixtures), not at the adapter. There is no path from a
normalized alert to the exposures diffextract needs - the missing link is a
FITS cutout product the adapter (or a bridge) can emit and diffextract can
load. This is integration TODO gap-12.

## 2. Options considered

### Option A - Adapter emits FITS cutout products alongside normalized alerts

Extend the adapter's `RawProduct` types / raw manifest with cutout product
references (and synthesized cutout bytes in Phase 1); diffextract gains
nothing (its `load_exposure` already reads any conforming FITS).

- **Pros:** faithful to parent §3.4/§3.5 and §4.1 (the adapter is the single
  product producer; raw manifest + sha256 per product; pixels as real FITS
  products); diffextract unchanged; the integration e2e starts at the
  adapter; the established base64 push path covers binary fixtures
  (diffextract's 10 FITS at 135,360 B each pushed cleanly).
- **Cons:** the adapter's Phase 1 replay packets are synthetic JSON with no
  real pixels - cutout bytes must be synthesized (deterministic seeded
  generator, documented as synthetic, same discipline as existing fixtures);
  the adapter grows binary-production responsibility (new tests); adapter is
  a frozen sibling in the current task - implementation lands in the next
  session's scope.
- **Files touched:** adapter (models, adapter, manifest writer, tests),
  integration (pipeline step 0, e2e test), new committed fixtures (binary
  FITS, base64 push).
- **Test impact:** adapter suite grows (cutout production + determinism +
  quarantine/checkpoint unchanged); diffextract gains a round-trip test;
  integration e2e re-pointed to start at the adapter.
- **Binary fixtures produced:** yes (FITS) - push implications: base64 via
  `GITHUB_COMMIT_MULTIPLE_FILES` (precedent exists); size budget recommended
  <= 256 KB committed total.

### Option B - New thin bridge service (`services/ingest_fits_bridge`)

A new package converts adapter alert JSON + cutout bytes into diffextract
`ExposureInput`/FITS products.

- **Pros:** clean separation (adapter stays JSON-only per its current
  contract); the bridge owns alert-to-pixels conversion; diffextract and the
  adapter both unchanged; independently testable.
- **Cons:** a new service means a new pyproject/config/TODO/README and a
  second checkpoint/quarantine surface for Phase 1 scope; the pixel problem
  is identical to Option A (the bridge must still synthesize or obtain cutout
  bytes); the chain becomes a three-hop (adapter -> bridge -> diffextract),
  adding wiring without adding capability; more boilerplate than value for
  Phase 1.
- **Files touched:** new package; integration wiring; tests.
- **Test impact:** bridge suite + integration e2e re-point; adapter/diffextract
  suites unchanged.
- **Binary fixtures produced:** yes if the bridge writes FITS (same push
  implications as A); none if it passes in-memory arrays (but then it is not
  a FITS product and the raw-manifest/hash chain weakens).

### Option C - Extend diffextract's `fixture_images` adapter to read the adapter's fixture format directly

No separate FITS files; diffextract reads the adapter's JSON/alert format
and synthesizes `ExposureInput` in memory.

- **Pros:** minimal code; no binary fixtures at all (push stays text-only);
  fastest to implement.
- **Cons:** unfaithful to parent §3.4/§3.5 - the chain would consume
  in-memory synthetic pixels labeled as fixtures rather than real products;
  the raw-manifest/hash provenance chain bypasses FITS entirely; couples
  diffextract to the adapter's JSON format (cross-service schema coupling,
  bad for independent versioning); grows a frozen sibling's fixture adapter
  beyond its fixture purpose (scope creep).
- **Files touched:** diffextract adapter (frozen sibling - requires a
  sibling freeze waiver), integration wiring.
- **Test impact:** diffextract suite grows format-coupled tests; integration
  e2e re-pointed.
- **Binary fixtures produced:** none.

## 3. Recommendation

**Option A.** The diffextract engine is FITS-based and the chain should stay
faithful to the parent §3.4/§3.5 design: the adapter becomes the single
producer of normalized alerts **and** referenced FITS cutout products (raw
manifest + sha256 per §4.1), diffextract loads them with its existing
`load_exposure`/`load_reference_stack` unchanged, and the integration e2e
starts at the adapter. Option B adds a service hop without solving the
pixel problem; Option C trades the provenance chain for convenience and
couples two services' formats. Phase 1 cutout bytes are synthesized
(deterministic seeded generator, documented as synthetic - the same
discipline as the existing synthetic fixtures); real Roman cutouts arrive
with live archive integration.

## 4. Interface sketch

- **Adapter output extension:** the raw manifest gains a `cutout_products`
  list per normalized alert; each entry:
  `{product_kind: SCIENCE|REFERENCE|DIFFERENCE, fits_uri: file:// (Phase 1)
  or object-store key (production), sha256, shape: [ny, nx], header:
  {MJD_TDB, EXPTIME, FILTER, BANDPASS, SURVEY, NOISEADU, SATURATE}}`.
  The normalized alert envelope keeps referencing the manifest (no pixels in
  Avro, per §4.1). The adapter synthesizes cutout bytes deterministically
  (seeded per packet: source parameters from the packet's declared fields ->
  Gaussian source + noise planes; variance plane uniform from NOISEADU).
- **Diffextract input adapter changes:** none required. `load_exposure`
  reads any conforming FITS; the header contract above is the interface.
  (Optionally, a thin `load_cutout_manifest(manifest_path)` helper in the
  integration harness - not in diffextract - maps manifest entries to
  `ExposureInput` via the existing loaders.)
- **Integration pipeline step 0:** adapter replay (replay dir -> normalized
  alerts + cutout manifest) -> integration harness loads exposures via
  `fixture_images.load_exposure` / `load_reference_stack` -> existing
  diffextract -> anomaly -> crossmatch -> triage -> record -> zod chain.
- **Fixture strategy:** committed binary fixtures = a small deterministic
  cutout set (recommended 64x64 or 128x128 float32, ~16-64 KB each, <= 256 KB
  total); a committed text regeneration script (deterministic seed) so
  fixtures are reproducible; push via base64 (established precedent).
  Production pixels live in object storage (§4.1), never in the repo.

## 5. Test plan

- **Adapter-side (unit):** cutout bytes produced per alert (FITS opens,
  header keys match the manifest, sha256 recorded); determinism across runs
  (same seed -> byte-identical FITS); poison classes still quarantined;
  checkpoint/resume unchanged; retry decorator unchanged.
- **Diffextract-side (unit):** `load_exposure` on adapter-produced FITS
  round-trips: `ExposureInput` fields (mjd_tdb, exptime, filter_id,
  bandpass_version, survey, variance from NOISEADU) match the manifest
  metadata; `load_reference_stack` on an adapter-produced reference stack.
- **Integration e2e:** the chain starts at the adapter (replay dir ->
  normalized alerts -> cutouts -> diffextract -> ... -> zod-valid §4.5
  record); the existing `injected.fits` path still works (injection-recovery
  matrix unchanged - diffextract's own fixture path is untouched).
- **Regression:** adapter 39-test suite and diffextract 131-test suite stay
  green (additive changes only); integration suite grows by the step-0 e2e
  test.

## 6. Estimated steps

Dependency-ordered checklist (S/M/L relative size, not time):

1. Extend adapter `RawProduct`/manifest model with `cutout_products` (S).
2. Synthetic cutout generator in the adapter (deterministic seed; header
   contract from section 4) (M).
3. Cutout byte writer + sha256 into the raw manifest (S).
4. Adapter tests: cutout production + determinism + quarantine/checkpoint
   unchanged (M).
5. Diffextract-side round-trip test (adapter FITS -> `ExposureInput`) (S).
6. Integration pipeline step 0 wiring + e2e test (chain starts at adapter)
   (M).
7. Fixture regeneration script + committed cutout fixtures (base64 push)
   (S).
8. Docs: adapter README, integration README/TODO updates, scope-note status
   flip to implemented (S).

Note: steps 1-5 touch frozen siblings (adapter, diffextract) - they land in
the implementation session's task scope, not this phase.

## 7. Open questions

1. **Real Roman cutout format vs synthetic fixtures:** Phase 1 stays
   synthetic (deterministic, documented). Should the synthetic cutout header
   contract match the eventual real Roman headers exactly, or be versioned
   separately and migrated when live archive integration lands?
   **RESOLVED (implemented 2026-12-16):** versioned separately and migrated
   later. Synthetic headers carry Roman-WFI-like keys (TAN WCS CTYPE/CRVAL/
   CDELT/CRPIX, MJD-TDB, EXPTIME, FILTER, BANDPASS, SATURATE, PSFSIGMA,
   NOISEADU) versioned via the `HDRVER` keyword = `astra-cutout-v1` (FITS
   keywords are limited to 8 characters, so the `ASTRA-HDR-VER` example is
   realized as `HDRVER`; provenance keys `SPID`/`NID`/`CKIN` are likewise
   8-char-safe). Real Roman headers migrate when live archive integration
   lands; the header contract is versioned, never silently changed.
2. **Binary fixture push handling:** base64 via `GITHUB_COMMIT_MULTIPLE_FILES`
   (established precedent) vs git-lfs vs object-store reference only.
   Recommended: base64 with a <= 256 KB committed budget + the regeneration
   script; confirm.
   **RESOLVED (implemented 2026-12-16):** base64 via the established path.
   Committed fixtures: 2 cutouts at 128x128 float32 = 69,120 B each,
   138,240 B total (well under the 1 MB budget and the 256 KB recommendation
   was relaxed to 1 MB by the task - actual usage is below both).
   Regeneration script: `services/ingest/rapid_replay_adapter/scripts/
   regenerate_cutouts.py` (byte-identical output verified across runs).
3. **Cutout bytes location in Phase 1:** adapter `out/` directory (file://,
   gitignored) referenced by manifest hashes, vs a new object-store stub.
   Recommended: file:// under `out/` for Phase 1; S3 per §4.1 in production.
   **RESOLVED (implemented 2026-12-16):** adapter-owned directories.
   Runtime cutouts go to the configured `cutout_dir` (adapter
   `config.example.yaml`: `.local/cutouts`, gitignored; the integration
   step 0 repoints it under `out/adapter_step0/cutouts` via the wiring
   override). Committed fixtures live under
   `services/ingest/rapid_replay_adapter/tests/fixtures/cutouts/` and are
   referenced by the manifest via `file://` URIs + sha256 (the bridge
   verifies the hash before loading). S3 per parent §4.1 in production.
4. **DIFFERENCE product provenance:** Roman RAPID delivers pre-computed
   difference images; should the adapter pass through a provider-supplied
   DIFFERENCE cutout when the packet declares one, or should diffextract
   always compute the difference (§3.4) and the adapter emit only
   SCIENCE/REFERENCE? Recommended: pass-through when declared, compute
   otherwise - confirm.
   **RESOLVED (implemented 2026-12-16):** the adapter emits **science +
   reference only** - no DIFFERENCE product is generated (the task's
   Step 2.1 default wins over the scope note's original recommendation:
   the Phase 1 synthetic packets declare DIFFERENCE references with no
   bytes behind them, and diffextract computes the difference per §3.4).
   The bridge requires both CUTOUT_SCIENCE and CUTOUT_REFERENCE per entry
   and raises a typed BridgeError otherwise; provider-supplied DIFFERENCE
   pass-through is a live-integration concern (recorded for Phase 2
   Option B), not a Phase 1 bridge feature.

## Follow-ups (frozen-sibling needs recorded per task F3/E2)

- Adapter changes (steps 1-4) require lifting the adapter freeze in the
  implementation session's task file.
- Diffextract changes (step 5) require lifting the diffextract freeze (or
  confining the change to the integration harness's own loader, which is the
  recommended alternative - step 5 can live entirely in `services/integration`
  with no diffextract edit).
- No other sibling needs changes for Option A.
