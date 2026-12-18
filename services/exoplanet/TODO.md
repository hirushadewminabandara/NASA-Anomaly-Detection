# Exoplanet TODO — deferred items, provisional constants, gaps (Phase 2 Tract 5)

Everything below is deliberately OUT of this scaffold tract or is a documented
provisional value. The §4.8 `TransitCandidate` schema is verbatim — **zero
invented fields** (R11). Categories mirror the sibling services:
real parent-schema gap | deferred scope | provisional constant (scaffold note,
pending calibration — NOT an invented parent field).

## Provisional constants (scaffold notes, pending calibration)

These are algorithmic tuning values for rules §3.8 states qualitatively (or
not at all) without a parent-fixed number. They are NOT presented as
parent-fixed; they live here (and in `config.example.yaml`, marked
[PROVISIONAL]) pending the calibration sign-off, mirroring the crossmatch
provisional-constants precedent.

- `bls.quality_concentration_max` (0.5) — §3.8 item 2 says "no quality-flag
  concentration" without a fraction; the in-transit non-zero-quality fraction
  gate is provisional.
- `bls.frequency_oversample` / `phase_offsets` / `duration_grid_size` /
  `refine_factor` — grid-resolution choices (implementation detail, not a
  science threshold).
- `vetting.vshape_slope_threshold` (config) + the V-shape inner/outer
  mean-depth ratio threshold (`_VSHAPE_RATIO_THRESHOLD` = 1.5) — §3.8 item 4
  says "clear V-shaped egress/ingress" without a number. The ratio is
  noise-robust (per-point noise can equal the depth, which broke the earlier
  per-point plateau-fraction formulation).
- BLS box-depth recovery bias — on the injection fixture the recovered depth
  runs ~20–30% low (measured 20.7%: 951 vs 1200 ppm). Causes: the flatten
  running-median pull-down (the transit occupies ~8% of the ≥5×-duration
  window) + box-fit discretization. The documented recovery tolerances are
  period 0.15%, epoch 10 min, duration 15%, depth 30% (test_bls.py pins
  them). BLS depth is the detection statistic; the precise depth needs a
  transit-model refit (future refinement tract).
- `vetting.contamination_ratio_flag` (0.5) — §3.8 item 6 names the
  flux-weighted contamination but no dilution flag threshold.
- `vetting._CENTROID_SYSTEMATIC_FLOOR_PIX` (0.01) — §3.8 item 5 names
  "systematic floors" without a value.
- `classifier` score weights + `_VARIABILITY_DOMINANT` (2.0) + the
  disposition precedence (detection guard → quality → centroid →
  variability → secondary/odd-even → planet; scope note D7) — §3.8 item 7
  says "a calibrated model produces" the disposition; the scaffold's
  deterministic score→probability mapping and ordering are provisional
  (no ML training, D7).
- `registry._EPOCH_TOL_CYCLES` (0.1) + the agreement→posterior anchors
  (Confirmed 0.999 / Probable 0.90+0.09·q / harmonic 0.10+0.40·q) — §3.8 gives
  the period tolerance and the tier boundaries (parent-fixed) but not the
  epoch tolerance or the full posterior mapping.
- `tls` "minimal TLS-compatible check" — the box-scan SDE proxy + trapezoid
  shape diagnostic stand in for the full `transitleastsquares` Bayesian
  evidence (documented boundary, D5/D11).

## Deferred scope (future tracts)

- **Live MAST run** — `mast_adapter.production_search` is documented +
  import-guarded but never executed; first-live-run validation is human-only.
- **Live registry crossmatch** — NASA Exoplanet Archive (TAP/PyVO), TESS EB
  catalog, TOI/KOI alias lookups are fixture-backed; live queries deferred.
- **ExoFOP upload** — account-authenticated web/bulk interface (§3.8 matrix);
  deferred to the live-run / reporting tract (production credentials isolated
  in the reporting service).
- **Persistence wiring** — the candidate is emitted as dict/JSON; wiring into
  `services/persistence` repositories is a future tract (D9/D10, not imported
  here).
- **Integration transit scenario** — an additive transit case in
  `services/integration` is allowed only if clean + self-contained (61 tests
  stay green); not added in this tract.
- **TPF centroid live test** — centroid vetting is exercised with a synthetic
  centroid series; a real TPF `estimate_centroids` path is deferred with the
  live MAST run.
- **Parquet replay products** — §3.8/§4.4 target Parquet; the offline scaffold
  writes CSV/JSON replay artifacts (documented choice, D3).
- **Per-transit S/N floor** (PHASE1_EXIT_REVIEW theme 12 / B.4) — deferred
  with the classifier calibration.

## Real parent-schema gaps

- None for the `TransitCandidate` schema itself (§4.8 is complete and matched
  verbatim). The provisional constants above are calibration backlog, not
  parent-schema gaps.
- Carried awareness (no action this tract): PHASE1_EXIT_REVIEW §4 theme 3
  (§4.1 candidate_id uuid vs string mocks) — this track uses a UUIDv5
  candidate_id per §4.1; theme 12/B.5 tier boundaries are parent-fixed and
  mirrored here.

## First-live-run validation (2026-12-18, Prompt F)

`scripts/live_validation.py` exercised the exoplanet live path (results:
LIVE_VALIDATION_REPORT.md). Validated + pending:
- [x] MAST light-curve discovery WORKS live: 42 two-minute SPOC products for
      TIC 261136679 (Sector 01, 2018) - the parent 3.8 discovery path is confirmed.
- [ ] MAST light-curve download/extraction: hit a lightkurve version/collection
      API issue (empty column_labels) - pin/handle the download API, then run the
      package preprocess + bls_search on a real LC (no BLS numbers claimed yet).
- [x] NASA Exoplanet Archive TAP (pscomppars) works: 704 columns; pl_orbper
      (period) + pl_name (name) PRESENT -> the registry parser would accept period+name.
- [ ] Registry epoch leg: pl_timetrans is NOT a pscomppars column - the
      epoch_bjd_tdb source/mapping is a follow-up. Live registry NOT wired (by design).
- [ ] TESS EB: skipped (bulk CSV, no live per-object endpoint).

How to run (transient deps, E4): `cd services/exoplanet && uv run --with astroquery
--with lightkurve --with astropy python scripts/live_validation.py`

## Prompt G follow-up discovery (2026-12-18)

- NASA Exoplanet Archive epoch column RESOLVED: the transit midpoint is
  `pl_tranmid` (pscomppars, 704 columns). The registry epoch leg maps
  epoch_bjd_tdb <- pl_tranmid (confirm the BJD reference / -2450000 conversion
  when the live registry is wired). `pl_timetrans` (the first guess) is NOT a
  pscomppars column.
- MAST lightkurve extraction: still pending (the download returned empty
  column_labels / a sequence-array error); the chosen fix path (download_all()[0]
  vs a version pin vs astroquery+astropy) is a follow-up - not yet applied.

## Phase 1.5 (2026-12-18)

- NASA Archive epoch column confirmed `pl_tranmid` (pscomppars, 704 cols).
  registry.py keys on `epoch_bjd_tdb` (no `pl_timetrans` reference), so no code
  change; the pl_tranmid -> epoch_bjd_tdb mapping (confirm the BJD reference)
  is recorded for the future live registry wiring.
- Lightkurve extraction fix (the `sr.download()` empty-column_labels error):
  deferred to the Phase 2 validation-script path; chosen approach
  `sr.download_all()[0]` (fallback: astroquery.mast + astropy.io.fits).
