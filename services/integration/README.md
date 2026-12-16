# ASTRA Phase 1 integration harness

Wires the frozen science services end-to-end on **real fixture data** and
proves they compose:

```
science FITS (diffextract fixture)
  -> diffextract engine.run -> DetectionRecord(s)   (Avro-validated by
                                                     diffextract's own
                                                     engine.run(avsc_path=...))
  -> bridge diff_to_anomaly  -> DetectionInput       (deterministic feature
                                                     vector + seeded synthetic
                                                     light curve; feature_hash
                                                     via anomaly's OWN hasher)
  -> bridge anomaly_models   -> model fixtures       (hash-keyed, pinned
                                                     versions; written into the
                                                     integration-owned dir)
  -> anomaly AnomalyEngine.score -> ScoreResult      (real_probability,
                                                     anomaly_score, ood_score,
                                                     priority_inputs)
  -> bridge to_crossmatch    -> §4.5 candidate JSON + catalog fixtures
  -> crossmatch crossmatch_candidate -> CrossMatchResult
  -> bridge to_triage        -> triage candidate + crossmatch result (verbatim)
  -> triage decide -> TriageDecision                 (next_state, priority,
                                                     queue_tier, exploration_flag,
                                                     audit event)
  -> bridge to_candidate     -> assembled §4.5 candidate record
                                                     (all blocks + Phase 1 §4.2
                                                     evidence fields + extension)
  -> validate_zod            -> REAL web BFF zod schema via node/tsx (exit 0)
  -> compatibility.py        -> boundary-by-boundary field mapping report
```

The harness **imports** the sibling engines (path dependencies in
`pyproject.toml`) and **reads** their fixtures read-only. It never
modifies a sibling (task F1), never re-implements sibling logic, never
queries live catalogs, never reads real sky pixels, and implements no
persistence/Kafka/APIs (task R7).

## Install

Python 3.11+ (3.13 recommended; the sibling stack pins `<3.14`).

```powershell
cd "E:\AI PROJECT\NASA\services\integration"
uv venv --python 3.13
uv sync --extra dev
```

pip works too (the sibling deps are PEP 508 `file://` direct references):

```powershell
python -m venv .venv && .venv\Scripts\activate
pip install -e ".[dev]"
```

The zod-validation tests need the web workspace's `node_modules` (tsx +
zod). If absent, run `npm install` in `services/web`; until then those
tests **skip with a clear reason** (task R9 - never silently).

## Run

```powershell
uv run --extra dev python -m integration --config config.example.yaml
```

With explicit overrides (task R4 form):

```powershell
uv run --extra dev python -m integration --config config.example.yaml `
  --science ..\diffextract\tests\fixtures\exposures\cases\injected.fits `
  --reference-stack ..\diffextract\tests\fixtures\exposures\stack_5 `
  --out out\candidate_integrated.json `
  --compat-report out\compatibility_report.md
```

Exit codes: **0** success | **1** missing fixture/IO | **2** bad config |
**3** zod validation failure.

Artifacts (under `out/`, gitignored): `candidate_integrated.json`
(bundle: detections, score, crossmatch result, triage decision, assembled
candidate record, zod result, config hashes), `compatibility_report.md`
(the boundary report), the intermediate sibling-loader JSONs
(`crossmatch_candidate.json`, `triage_candidate.json`,
`triage_crossmatch.json`), the patched crossmatch config, and the
runtime anomaly model fixtures + embeddings under `out/anomaly_models/`.

## Test

```powershell
uv run --extra dev pytest
```

~38 tests: bridges (feature groups/bounds, determinism, seeded light
curve, feature_hash via anomaly's own function, model-fixture scoring,
candidate-id derivation, catalog fixtures, sibling-loader round-trips),
e2e (full chain on injected.fits, scenario outcome, clean.fits documented
path, pinned-hash determinism), compatibility (six boundaries, AC7
invariant, TODO anchors), config (every invalid shape raises), CLI
(exit codes 0/1/2/3, --help, output overrides).

The session-scoped pipeline fixture runs the full chain once (~1 min;
the diffextract stage dominates) and every e2e/compatibility test
asserts against its artifacts.

## Discovered APIs (task R1 - read, never guessed)

| module | import name | engine entry | config loader | input/output types used |
|---|---|---|---|---|
| diffextract | `diffextract` | `engine.run(science, config, *, reference=None, stack=None, avsc_path=None) -> ExtractionResult` | `DiffExtractConfig.from_yaml(path)` | `adapters.fixture_images.load_exposure(path)` / `load_reference_stack(dir)` -> `ExposureInput`; `DetectionRecord` (+ `PhotometryBlock`, `ShapeBlock`, `PositionCovariance`), `ExtractionResult`; Avro validation via `run(avsc_path=...)` (diffextract's own `validate_detection_record`) |
| anomaly | `anomaly` | `AnomalyEngine(config).score(DetectionInput) -> ScoreResult` | `AnomalyConfig.from_yaml(path)` / `from_dict(raw, base_dir)` | `DetectionInput{detection_id, features, crossmatch_result, local_density, priority_inputs}`; `ScoreResult`; `feature_hash.compute_feature_hash(...)`, `feature_hash.canonical_sha256`, `abstain.flatten_numeric` |
| crossmatch | `crossmatch` | `engine.crossmatch_candidate(CandidateRecord, CrossmatchConfig) -> CrossMatchResult`; `engine.load_candidate(path)` | `CrossmatchConfig.load(path)` (fixture_dir resolved against the config file's dir, must exist) | `CandidateRecord` (built from the §4.5-subset JSON via `load_candidate`); `CrossMatchResult.to_dict()` (the §4.5 crossmatch block) |
| triage | `triage` | `engine.decide(candidate, crossmatch, config, *, now=None) -> TriageDecision` | `config.load_config(path)` (validates gate + weights sum) | `models.load_candidate(path)` / `models.load_crossmatch(path)` (JSON); `TriageDecision.to_dict()` |
| rapid_replay_adapter | (not wired - TODO gap-12) | - | - | fixtures carry normalized alert JSON, not FITS cutouts |

Package names (for the path dependencies): `astra-diffextract`,
`astra-anomaly`, `astra-crossmatch`, `astra-triage`.

## Scenario choice (task R2 step 5)

`no_match_everywhere` - every required catalog (Gaia DR4, TwoMass,
AllWISE, NED, SIMBAD, MPC) answers `NO_MATCH_WITHIN_COVERAGE`, so the
global known posterior stays at the NO_COUNTERPART prior (0.03), the
maximum identity tier is `NO_MATCH`, coverage utility is 1.0, every query
is terminal, the MPC screen is `SCREENED_CLEAR`, and - with the triage
gate ON - the candidate routes to **PENDING_REVIEW**.

Verified deterministic outcome (pinned in
`fixtures/ground_truth/expected_scenario.json`, asserted by
`tests/test_pipeline_e2e.py`):

- detection: `d0b2e083-4ebf-5454-8336-8e34c2c114c6` (1 detection from
  `injected.fits` + `stack_5`)
- candidate_id: `15eef39c-6556-5dcf-a0bb-14b035b5bb7c` (UUIDv5, pinned)
- score: real_probability 0.97, anomaly_score 0.85, ood_score 0.15,
  conformal set (`REAL`,), priority_input_source `config` (C/R/U/F/E all
  0.5 - the upstream producer is unresolved; triage TODO item 1)
- triage: next_state `PENDING_REVIEW`, priority 0.605
  (= 0.30*0.85 + 0.70*0.5), queue_tier `P2`, exploration_flag `False`,
  transition_reason `INELIGIBLE_COMPLETE_EVIDENCE` (single exposure ->
  eligibility condition 4 unmet; gate ON routes to review)

## Zod validation mechanism (task R9)

`scripts/validate_candidate.mts` imports the **actual**
`services/web/bff/src/schemas/candidate.ts` through tsx - never a copy,
never a re-implementation. It accepts a bare record, an integration
bundle with a `candidate` key, `{"candidates": [...]}`, or a top-level
array, and exits 0 (all valid) / 1 (invalid; zod issues printed) / 2
(usage/IO). The harness runs it as `node <config node.tsx> <script>
<record.json>`; a non-zero exit becomes `ZodValidationFailure` (CLI exit
3). The tsx path + node executable are config (`node.tsx`,
`node.executable`), resolved against the config file's directory.

## Fixture layout (task R3/F5 - text-only, FITS referenced by path)

- `fixtures/catalogs/no_match/` - six committed catalog fixtures in the
  crossmatch format (`<catalog>_<candidate_id>.json`), keyed by the
  deterministic candidate id. If a run uses a different science fixture,
  the bridge materializes the scenario fixtures for the runtime id into
  `out/catalogs/` (never silently).
- `fixtures/lightcurves/baseline_template.json` - the synthetic baseline
  (48 points, seeded, documented in `fixtures/README.md`).
- `fixtures/anomaly_models/conformal_calibration.json` - static
  calibration fixture (hash-independent quantile).
- `fixtures/ground_truth/expected_scenario.json` - the pinned scenario
  outcome asserted by the e2e tests.
- diffextract's FITS fixtures are referenced by **relative path** in
  `config.example.yaml` and never copied here (the next push stays
  text-only).

## Adapter entry (Phase 2 FITS bridge, Option A)

`chain_entry` selects where the chain starts (the default
`diffextract_fixture` keeps the pinned baseline):

- `diffextract_fixture`: diffextract's own FITS fixtures (the baseline;
  unchanged behavior).
- `adapter`: step 0 runs the `rapid_replay_adapter` CLI as a subprocess with
  a wiring-override config under `out/adapter_step0/`, bridges its
  `cutout_manifest.json` to ExposureInputs via diffextract's OWN loader
  (sha256-verified; `bridges/adapter_to_diffextract.py`), and feeds the
  first alert's paired science+reference cutouts to diffextract. The adapter
  emits deterministic 128x128 float32 cutouts (`HDRVER=astra-cutout-v1`);
  no DIFFERENCE product (diffextract computes the difference, parent §3.4).
  Design and resolved defaults: `PHASE2_FITS_BRIDGE_SCOPE.md` (repo root).
  The empty path (no valid alerts) completes with the documented clean
  outcome (zod skipped, exit 0).

## Design notes (task R7)

The sibling contracts are frozen dataclasses with strict E2-style
loaders (every missing field listed at once), so this package uses
stdlib `dataclasses` for its own wiring types and adds **no pydantic** -
there is no nested-validation surface left that the sibling loaders do
not already enforce at the boundary. All thresholds/versions/boundaries
live in each sibling module's own config; `config.example.yaml` wires
paths, the scenario and the outputs only (the two documented wiring
overrides - anomaly fixture paths, crossmatch `fixture_dir` - change
wiring, never thresholds).
