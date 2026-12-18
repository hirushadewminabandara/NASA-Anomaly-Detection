# ASTRA Exoplanet Transit Discovery Track Scaffold (Phase 2 Tract 5)

Standalone scaffold for the parent §3.8 exoplanet track: MAST TESS/Kepler/K2
product access (fixture-backed), preprocessing, BLS + TLS transit search, the
§3.8 hard-vetting suite, a fixture-backed vetting classifier, registry
crossmatch (NASA Exoplanet Archive / TESS EB / TOI-KOI), and `TransitCandidate`
emit in the §4.8 schema.

**Standalone in this tract.** It does NOT import `services/persistence` and is
not wired into crossmatch / triage / web / integration (a future tract does
that). Fully offline: synthetic fixtures only, no network at test time. The
decision record is `PHASE2_EXOPLANET_SCOPE.md` at the repo root (D1-D11).

## Layout

```
pyproject.toml            package + pytest config (uv; numpy + PyYAML runtime, pytest dev)
config.example.yaml       every §3.8 threshold + path (R12: nothing hardcoded)
src/exoplanet/
  config.py               typed loader; ConfigError -> CLI exit 2
  models.py               LightCurve, TransitCandidate (§4.8 verbatim), results
  preprocessing.py        §3.8 item 1: retain raw / normalize / flatten / outliers / stitch
  bls.py                  §3.8 item 2: box-fit periodogram, median/MAD SDE, gates
  tls.py                  §3.8 item 3: corroboration + harmonic/model comparison
  vetting.py              §3.8 items 4-6: odd/even, secondary, V-shape, centroid, contamination
  classifier.py           §3.8 item 7: fixture-backed disposition scaffold (no ML)
  registry.py             §3.8 registry likelihood + item 8: tiers, REDISCOVERY
  mast_adapter.py         §3.8 source matrix: documented production path + fixture discovery
  pipeline.py             preprocess -> BLS -> TLS -> vetting -> classify -> registry -> emit
  adapters/               fixture loaders (light curves, registry, candidate schema)
  __main__.py             CLI: --config --lightcurve -> TransitCandidate JSON
tests/                    pytest suite (offline; synthetic fixtures)
```

## Setup and tests

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+).

```bash
uv sync --extra dev
uv run --extra dev pytest -q
```

No external services, no network. `astroquery` / `lightkurve` /
`transitleastsquares` are NOT dependencies (the production MAST path is
documented + import-guarded; tests use the fixture adapter).

## CLI

```bash
uv run --extra dev python -m exoplanet \
  --config config.example.yaml \
  --lightcurve tests/fixtures/lightcurves/transit_injected.csv
```

Emits the `TransitCandidate` JSON (§4.8) to stdout. Exit codes: `0` success,
`1` missing fixture, `2` bad config. Optional `--registry-dir`,
`--output-dir` (writes a replay manifest + periodogram CSV), `--target-id`,
`--mission`, `--sector`.

## Boundaries (what this scaffold does NOT do)

- No live MAST / live NASA Exoplanet Archive / live TESS EB queries — fixtures
  only. First-live-run validation is human-only (D1).
- No ExoFOP upload (account-authenticated web interface — deferred to the
  live-run / reporting tract).
- No ML training — the vetting classifier is a deterministic fixture-backed
  scaffold (D7), same discipline as the anomaly module.
- No persistence import or wiring (D9/D10).
- No invented `TransitCandidate` fields — the schema is §4.8 verbatim (R11).
- Provisional (non-parent-fixed) constants — quality-concentration fraction,
  V-shape plateau, centroid systematic floor, classifier score weights,
  registry posterior anchors — are recorded in `TODO.md` pending calibration;
  the §3.8-fixed thresholds (SDE 7.0/7.1, depth_snr 8, ≥3 transits, Z_oe 3/5,
  secondary >5, Z_centroid 3/5, Gaia 60", P ≥ 0.80, tiers 0.10/0.90/0.995) come
  from config and are parent-fixed.

## Live validation (first-live-run)

`scripts/live_validation.py` exercises the exoplanet live path: MAST light-curve
discovery for TIC 261136679 (+ the package preprocess/BLS once the lightkurve
download API is resolved) and the NASA Exoplanet Archive TAP registry contract.
It is a LIVE-network script (unit tests stay offline) and uses transient deps:

    cd services/exoplanet
    uv run --with astroquery --with lightkurve --with astropy python scripts/live_validation.py

Output: `live-validation/exoplanet_live.txt`. See `LIVE_VALIDATION_REPORT.md`
(repo root) for the 2026-12-18 results (MAST discovery validated; LC extraction +
epoch mapping + TESS EB pending).
