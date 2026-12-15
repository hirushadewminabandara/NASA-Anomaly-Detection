# ASTRA artifact + anomaly scoring (Phase 2 scaffold)

Takes a detection feature vector (cutout descriptors, mask metadata,
photometric features, light-curve features) and emits versioned scores,
uncertainty, a split-conformal set for P(real), an embedding reference
with nearest neighbors, a canonical feature hash, the
`known_but_anomalous` / `crowded_field_ambiguity` flags, and the
priority-formula inputs C/R/U/F/E. Failure modes (distribution shift,
corrupt tensor, model mismatch, insufficient input) abstain instead of
emitting scores, preserving model versions and hashes.

This is a **fixture-backed scaffold**. It does not train ML models, read
pixels, query catalogs, persist results, or serve endpoints - real
models arrive in a later phase when training data and compute are
available. Parent ASTRA_Implementation_Architecture.md section 3.4
("Artifact and anomaly scoring") and Phase 1 sections 3.4/6.1, Appendix
B.3/B.6 are the binding specs; every deviation or gap is recorded in
TODO.md (E2 policy: record, never guess silently into a parent schema).

## Install / test / run (fresh environment)

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```powershell
cd services/anomaly
uv sync --extra dev            # create .venv, install PyYAML + pytest
uv run --extra dev pytest -q   # 146 tests, no network, no services
```

Score one detection (R12):

```powershell
uv run python -m anomaly --config config.example.yaml `
    --detection tests/fixtures/detections/detection_clean_high_anomaly.json
```

or after `uv sync`, via the console script:

```powershell
uv run anomaly --config config.example.yaml --detection <fixture> [--pretty]
```

Exit codes (documented; no silent defaults after config failure):

| code | meaning |
|------|---------|
| 0 | scored - **including a legitimate abstained result** (valid output) |
| 1 | detection fixture load error, or a fixture deployment error (missing/invalid model, calibration or embedding fixtures) |
| 2 | invalid configuration (stderr message; task R14 / AC6) |

## Score semantics (R11 - read this first)

`anomaly_score` is a **ranking-only score in [0, 1], not a calibrated
probability** (parent section 6.1: it must never be presented as a
discovery probability). The only field named `*probability` in the
entire emitted result is `real_probability`, which IS calibrated
(split-conformal, below). No field anywhere is named
`anomaly_probability`. `ood_score` is likewise a distance-from-support
score, not a probability.

The emitted `scores` block projects the parent section 4.5 subset this
module owns: `real_probability`, `anomaly_score`, `ood_score`,
`score_semantics_version`. `priority` is deliberately absent - it is
the triage module's output, computed from `A` (this module's
`anomaly_score`) plus C/R/U/F/E.

## Calibration method (R3)

Binary **split conformal prediction** over the calibration fixture's
`(feature_hash, true_label, real_probability)` tuples:

- Nonconformity score of a calibration point: `s = 1 - p_true_label`
  (`s = 1 - real_probability` for REAL, `s = real_probability` for
  ARTIFACT).
- Quantile: `k = ceil((n + 1) * (1 - alpha))`; `q` is the k-th smallest
  score. When `k > n` the finite-sample convention `q = max(s)` applies
  (conservative; guarantees marginal coverage at small n).
- Prediction set for a new real_probability `p`:
  `{REAL if 1 - p <= q, ARTIFACT if p <= q}`. If the set is empty, the
  argmax label is added - **the emitted set is never empty**.
- `alpha` is config-driven (default 0.05, provisional). **Direction:**
  smaller alpha -> larger q -> larger (or equal) conformal set,
  monotonically non-decreasing as alpha decreases. This direction is
  tested (`test_calibration.py::test_alpha_changes_set_size_direction`).

All numeric values are PROVISIONAL per Appendix B.6. Calibration owner:
"H. Dewmina (provisional; astronomer approval required before
production)".

## Flags (R7, R8)

- `known_but_anomalous` (bool): True only when a crossmatch result is
  present AND `known_object_probability >= known_probability_min`
  (provisional 0.995, mirrors the parent section 3.6 AUTO_CLOSED_KNOWN
  bound) AND `anomaly_score >= anomaly_min` (provisional 0.5). Any None
  input yields False - no flag without evidence. Both thresholds are
  config-driven. The flag routes the candidate to science review; it
  never renames the state and never implies identification. Fills
  triage TODO item 2.
- `crowded_field_ambiguity` (**tri-state**, documented per R8):
  `True` when `local_density` exceeds the config-driven
  `density_threshold` (provisional 0.60, strict `>` comparison),
  `False` when it does not, `None` when the density is unavailable
  (field absent or null). "Unavailable" is deliberately distinct from
  "not crowded". Fills triage TODO item 3 (parent section 4.5 carries
  no such field and section 3.6 gives it no numeric definition).

## Priority inputs (R9): computed vs fixture-provided

The priority formula consumes `A` (anomaly score - produced by this
module as `anomaly_score`) plus C/R/U/F/E (class utility, rarity,
urgency, feasibility, evidence quality). Parent section 4.5 carries no
fields for C/R/U/F/E and the upstream producer is unresolved (triage
TODO item 1). This module is that upstream producer's scaffold; it
resolves the five inputs with a documented priority order and **never
invents derivations from raw features**:

1. `detection.priority_inputs` - **fixture-provided** values, used
   as-is (`priority_input_source: "fixture"`).
2. `features.priority_inputs` - an upstream producer's block inside the
   feature vector; all five keys must be present and 0..1 floats
   (`priority_input_source: "features"`).
3. `config.priority_input_defaults` - declared scaffold defaults
   (provisional 0.5 each, config-driven)
   (`priority_input_source: "config"`).

In production, C/R/U/F/E require the catalog, cadence and SSO-screening
modules, which do not exist yet (TODO.md). The emitted block is
field-for-field identical to `services/triage/models.py::PriorityInputs`
(verified by an AST-based test in `test_priority_inputs.py`).

## Abstention (R6)

Four documented reasons, checked pre- and post-model in this order:

| reason | trigger | feature_hash |
|--------|---------|--------------|
| `CORRUPT_TENSOR` | NaN/Inf anywhere in the feature vector; or a schema failure: a required group that is not a mapping, or a feature declared in `feature_bounds` that is missing/non-numeric (TODO.md item 10) | `None` only for NaN/Inf (undefined - cannot enter a canonical payload, Appendix B.3); preserved for schema failures |
| `INSUFFICIENT_INPUT` | a required feature group missing/empty | preserved |
| `DISTRIBUTION_SHIFT` | a checked feature outside its configured `[min, max]` bound | preserved |
| `MODEL_MISMATCH` | an adapter's reported version differs from the config-pinned one | preserved |

On every abstention the `ScoreResult` preserves `model_versions` and
`config_hash`; no scores, conformal set, neighbors or derived flags are
emitted. An abstained result is valid output (CLI exit 0). Deployment
errors (missing/invalid fixtures, contract-violating model output) are
NOT abstentions - they raise documented exceptions (CLI exit 1).

## Configuration (R14)

Every threshold, version and fixture path lives in the YAML config;
nothing is hardcoded in the modules. An invalid config raises
`ConfigValidationError` listing every problem at once; the CLI exits 2.
There is no silent threshold default after config failure. See
`config.example.yaml` and the two policy fixtures under
`tests/fixtures/policies/` (`policy_default.yaml`,
`policy_abstain_strict.yaml` - the strict policy makes the same
detection abstain with `DISTRIBUTION_SHIFT`, proving the thresholds are
config-driven, not code-driven).

## Feature hash (R4, Appendix B.3)

SHA-256 of a canonical JSON payload carrying `detection_id`, the
feature vector, the pinned `model_versions`, the schema version and the
numeric rule version. Canonicalization: 12 significant decimal digits
rounded ROUND_HALF_EVEN, negative zero as `0.0`, NaN/Inf invalid
(raises), UTF-8 NFC strings, sorted object keys, array order preserved,
compact separators. Identical inputs reproduce the hash bitwise across
runs and machines under this declared rule.

## Embedding reference (R5)

Given a feature_hash, nearest neighbors (Euclidean) in the fixture
embedding space; `embedding_reference_uri` is
`fixture:<path-as-declared-in-config>#<feature_hash>`. Unknown hash ->
empty neighbor list, not an error (the fixture is a scaffold reference
space, not a catalog). References with a vector length different from
the query's are skipped (distance undefined; documented).

## Fixture layout

```
tests/fixtures/
  detections/   12 det_* variants (abstain/priority cases) + the 5 named
                AC fixtures (detection_clean_high_anomaly,
                detection_known_anomalous, detection_crowded_field,
                detection_ood, detection_artifact)
  models/       realbogus_/anomaly_/ood_<feature_hash>.json keyed on the
                REAL computed feature hash, plus conformal_calibration.json
  embeddings/   references.json (5 vectors; the demo hash included)
  policies/     policy_default.yaml, policy_abstain_strict.yaml
```

Model fixtures carry `{"score": 0..1, "uncertainty": >=0,
"model_version": "..."}`. Adapters report the fixture's OWN
model_version, never the config-pinned one - a fixture whose version
differs from the pinned one is exactly what MODEL_MISMATCH must catch.

## Design notes (R13)

- **Dataclasses, not pydantic.** The scaffold's validation is explicit
  and total (every loader lists every missing/invalid field at once and
  raises a documented error). Frozen dataclasses give immutability with
  zero extra dependencies; pydantic's coercion would silently repair
  exactly the malformed inputs this module must reject (E2/R14). The
  type-hint discipline pydantic would provide is enforced by the test
  suite instead.
- **One versioned model per task** (Phase 1 spec section 3): real/bogus
  is "one versioned model, not the parent five-member ensemble";
  anomaly is "one isolation forest, 500 trees, 128 engineered features"
  producing a ranking-only score. The fixture adapters stand in for
  those artifacts; the `interfaces.py` protocols are what the real
  models will implement.
- No external services, no network, no clock dependence in scoring;
  tests are deterministic.

## Tests

`uv run --extra dev pytest -q` - 146 tests across 14 modules covering
every AC1 requirement: interfaces/protocols, the three adapters,
calibration (exact quantiles, alpha direction, empty-set errors),
embeddings (top-k order, unknown hash, invalid fixtures), feature hash
(Appendix B.3 rules, the 0.123456789012345 -> 0.123456789012 example),
all four abstain reasons with R6 preservation, flags (both conditions,
tri-state), priority inputs (three sources, triage field-for-field AST
check), the engine end-to-end on all five named detections, and the CLI
exit codes 0/1/2.