# ASTRA image differencing + source extraction (Phase 2 scaffold)

Package `astra-diffextract` (module `diffextract`): the image-differencing
and source-extraction stage of ASTRA. It builds a deep same-band
reference from quality-screened exposures, registers and subtracts it
from the science exposure, extracts positive AND negative residual
detections, measures multi-method photometry and shapes, applies the
quality-downgrade policy, and emits `DetectionRecord`s that project the
parent section 4.3 Avro schema (`astra.detection.v1`) exactly, plus a
documented section 4.4 extension block.

**Scope (this phase):** differencing + extraction only. No persistence,
no Kafka, no API, no object storage - the engine is pure in-memory
(R11) and the CLI serializes JSON to stdout. Association (object_id),
forced-photometry table persistence, SFFT/ZOGY and the web UI are other
modules'/phases' jobs (see TODO.md).

## Install / run / test

```powershell
cd "E:\AI PROJECT\NASA\services\diffextract"
uv sync --extra dev                              # create .venv, install deps
uv run --extra dev pytest -q                     # 131 tests, 14 files
uv run python -m diffextract --config config.example.yaml `
    --science tests/fixtures/exposures/cases/injected.fits `
    --reference-stack tests/fixtures/exposures/stack_5 --pretty
```

CLI exit codes: **0** success (including a region rejection - a
documented outcome with `region_rejected: true` in the JSON),
**1** missing/malformed fixture or IO error, **2** invalid config or
invocation (no silent defaults after config failure).

## Dependency versions (verified)

Python 3.11+ (tested on 3.13.14), astropy 8.0.3, astropy-healpix
2.0.1, photutils 3.1.1, fastavro 1.14.0, numpy 2.5.5, scipy 1.18.1,
PyYAML 6.0.5, pytest 8.4.2. `pyproject.toml` ranges: numpy>=2,<3,
scipy>=1.11,<2, astropy>=7,<9, photutils>=2,<4, astropy-healpix>=1,<3,
fastavro>=1.9,<2, PyYAML>=6,<7.

## Module chain

`config -> models -> identity/healpix -> adapters -> wcs_registration
-> reference_builder -> differencing -> extraction -> photometry /
forced_photometry / quality -> engine -> __main__`

## Identity and provenance (section 4.1, R8)

- `native_detection_id` = `diffextract-<exposure_id>-<index:05d>`,
  assigned over a deterministic candidate ordering (polarity, y, x).
- `detection_id` = UUIDv5 over `source_id + source_product_id +
  native_detection_id + normalization_version` - the section 4.1
  formula **literally as written** (no separator).
- **UUIDv5 namespace:** the parent does not define one, so the scaffold
  pins a declared namespace in config:
  `d01023d8-8e95-51d2-9ded-a12ec1a6785e`
  (`identity.namespace_uuid`). This is a TODO gap, not a parent rule.
- `event_id` / `run_id` / `input_sha256` are deterministic UUIDv5/SHA
  derivations (Appendix B.3 canonical-JSON discipline); `run_id`
  reproduces from config_hash + science pixels + stack membership - no
  wall clock, no uuid4.
- `source_id` is the scaffold constant `"diffextract-scaffold"`: in
  production it comes from the ingest adapter upstream (TODO gap).

## Extension block beyond section 4.3 (section 4.4)

`DetectionRecord.to_avro_dict()` is the pure section 4.3 projection
(validated against the vendored `tests/fixtures/schemas/
astra.detection.v1.avsc` with a real fastavro round-trip).
`to_dict()` adds an `"extension"` key carrying the section 4.4 Parquet
columns section 4.3 does not define: `source_id`, `observation_date`
(Unix days = MJD-TDB - 40587), `survey`, `bandpass_version`,
`ingested_at_ms` (None - the ingestion pipeline assigns it; the Parquet
writer must populate). The section 4.3 -> 4.4 mapping question is
recorded in TODO.md.

## Documented simplifications (TODO gaps)

- **Differencing:** simplified PSF-matched subtraction (Gaussian kernel
  from the PSF width ratio). Parent section 3.4 names **SFFT default
  and ZOGY fallback after benchmark** - not implemented; the algorithm
  is recorded as `"simplified_psf_match"` in every DifferenceProduct.
- **Registration:** WCS-derived global offset + scipy spline shift
  (`wcs_shift_v0.1.0`). Parent requires **distortion-aware WCS
  registration to Gaia** and spatially varying kernels - not
  implemented. The scaffold does not measure pixel-content vs WCS-model
  disagreement.
- **PSF model:** isotropic Gaussian (sigma from header PSFSIGMA or
  config). The real Roman PSF is **asymmetric and position-dependent**.
- **Variance propagation:** `var_diff = var_sci + var_ref_conv +
  inflation * var_ref_conv` (independent-noise propagation through the
  squared kernel, plus the config-driven `differencing.psf_match_inflation`
  term approximating PSF-match correlation noise). Documented
  approximation, not a covariance model.
- **PSF-mismatch bounds:** provisional config defaults
  (`psf.width_ratio_min: 0.80`, `width_ratio_max: 1.25`); the parent
  names the failure mode without fixing bounds.
- **Sigma clipping:** median + 1.4826*MAD center (a mean-based clip
  provably cannot reject a single outlier at n=5). At small n the MAD
  scale is conservative: the stacked variance runs slightly above the
  R1 ideal (mean ~5.85 vs 5.0 on the fixture stack) - the safe side
  (under-detection over over-detection).
- **Kron truncation band:** the 5-sigma-contour segment truncates
  extended profiles, biasing the Kron moment low; tests assert a
  documented band (0.10-0.30 arcsec for the sigma=5 fixture) while
  flux recovery stays within 10%.
- **Curve of growth:** the correction scales the small-aperture flux
  toward the largest growth-curve radius (polarity-aware, so negative
  residuals are corrected too); sources more extended than the largest
  configured radius are under-corrected.
- **Background annulus:** not source-masked; a neighbor within
  `bg_outer_pix` contaminates the local background (fixture positions
  are chosen clear of neighbors).

## Quality policy (R6)

Flags: SATURATED, BAD_ASTROMETRY, PSF_MISMATCH, PERSISTENCE (stub -
upstream mask), GHOST (stub). The configured `quality.status_policy`
map **only downgrades** a measurement's status (severity MEASURED <
NON_DETECTION/UNKNOWN < MASKED < SATURATED < UNAVAILABLE); a bad
measurement is never silently converted into a good one. Region
rejection follows parent section 3.4: "reject affected regions or
lower quality, never treat nominal sigma as valid" - a structurally
invalid science WCS or an unshiftable offset rejects the region
(`region_rejected: true`, zero detections); a valid-but-offset WCS
proceeds with every detection flagged BAD_ASTROMETRY.

## Injection-recovery results (fixtures, nominal config)

| source | position error | flux error | efficiency |
|---|---|---|---|
| point (8000 ADU, sigma 2 pix) | 0.0366 pix (tol 1.0) | 2.57% (tol 10%) | 1/1 |
| extended (20000 ADU, sigma 5 pix) | 0.0766 pix (tol 1.0) | 2.02% (tol 10%) | 1/1 |

`test_injection_recovery.py` prints these numbers (run with `-s`).

## Fixture layout

```
tests/fixtures/
  exposures/stack_5/exp_001..005.fits   reference stack (MJD-TDB 61001-61005)
  exposures/cases/clean.fits            star field only            (MJD 61010)
  exposures/cases/injected.fits         + point source (90.5, 34.5), 8000 ADU
  exposures/cases/extended.fits         + gaussian (40, 88), 20000 ADU, sigma 5
  exposures/cases/saturated.fits        + clipped core (115, 40), SATURATE 60000
  exposures/cases/bad_wcs.fits          clean pixels, corrupt WCS (CDELT=0)
  ground_truth/injected_sources.json    positions, fluxes, ra/dec, field stars
  schemas/astra.detection.v1.avsc       vendored section 4.3 schema
```

Fixtures are synthetic 128x128 float64 FITS (background 100 ADU, noise
sigma 5 ADU via the `NOISEADU` header keyword -> uniform effective
variance plane, the section 3.5 point 2 "effective covariance
approximation"). **Adding fixtures:** generate deterministic FITS
(fixed seeds), add the case + a ground-truth entry, and load via
`diffextract.adapters.load_exposure` (missing/malformed files raise
typed `FixtureNotFound`/`FixtureInvalidError`, never bare OSError).
FITS files are binary - they need base64 encoding in Composio payloads
at push time.

## Tests

131 tests across 14 files (conftest + 13 modules), ~32 s on the
verified venv. First-run defects found and fixed during the suite's
development are listed in the phase report; none were weakened to pass.
