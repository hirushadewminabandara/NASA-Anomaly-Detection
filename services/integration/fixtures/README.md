# Integration fixtures - provenance

Everything in this directory is **integration-owned** and **text-only**
(task F5: the diffextract FITS fixtures are referenced by relative path
in `config.example.yaml` and never copied here, so the next push stays
text-only). Nothing here is a real sky product: no live catalogs, no
real pixels, no network (task R7).

## catalogs/no_match/

Six catalog fixtures in the **crossmatch fixture format**
(`<fixture_dir>/<catalog>_<candidate_id>.json`), one per Phase 1 required
catalog (Gaia DR4, TwoMass, AllWISE, NED, SIMBAD, MPC), all answering
`NO_MATCH_WITHIN_COVERAGE` - the `no_match_everywhere` scenario (task R2
step 5). This is the committed fixture set; the candidate id is the
**deterministic** UUIDv5 derived from the diffextract detection id
(`d0b2e083-4ebf-5454-8336-8e34c2c114c6`, namespace `NAMESPACE_OID`,
prefix `astra-integration:candidate:v1:` - pinned in
`src/integration/bridges/to_crossmatch.py`).

If a future run uses a different science fixture (different detection
id -> different candidate id), the pipeline's bridge **materializes**
the same scenario fixtures for the runtime id into `out/catalogs/`
(`materialize_catalog_fixtures`), so the chain never silently loses its
catalog coverage. `ensure_catalog_fixtures` reports the mismatch.

Content per fixture: `catalog`, `release`, `retrieved_at` (the fixed run
clock), `coverage_state: NO_MATCH_WITHIN_COVERAGE` (informative AND
terminal -> coverage_utility 1.0, evidence COMPLETE, SCREENED_CLEAR),
`local_depth_mag: null`, `footprint: {}`, `error: null`, `matches: []`.

## lightcurves/baseline_template.json

The synthetic light-curve baseline (48 points, MJD 61001.0 + 0.25 d
steps, flux ~90 nJy +/- 1.5 seeded gaussian, error 3.5 nJy; generated
with `random.Random(20261216)`). The `diff_to_anomaly` bridge perturbs
this template deterministically per detection id (+-5% flux scaling +
seeded gaussian noise) and summarizes it into the `lightcurve` feature
group. There is no real light-curve product in Phase 1 (TODO.md
deferred-2).

## anomaly_models/conformal_calibration.json

Static conformal calibration fixture (20 points: 15 REAL with
real_probability 0.99..0.85, 5 ARTIFACT with 0.30..0.05; `feature_hash`
labels are arbitrary - the conformal quantile depends only on the score
distribution, not on the query hash). Consumed by the anomaly engine's
calibration step via the config's `fixtures.calibration_path` (the
harness repoints it here; the anomaly config file itself is never
modified). The hash-keyed **model fixtures** and the **embedding
fixture** are written at run time into `out/anomaly_models/` by the
`anomaly_models` bridge (they depend on the runtime feature hash).

## ground_truth/expected_scenario.json

The expected outcome of the `no_match_everywhere` scenario: 1 detection
(deterministic detection id), candidate id, triage decision
(`PENDING_REVIEW`, queue tier, priority approximation, exploration
flag) and crossmatch outcome (NO_MATCH tier, coverage utility 1.0,
terminal queries, SCREENED_CLEAR, COMPLETE). `tests/test_pipeline_e2e.py`
asserts against this file. The exploration flag is pinned after the
first deterministic run (triage exploration seed 20261215, rate 0.05).
