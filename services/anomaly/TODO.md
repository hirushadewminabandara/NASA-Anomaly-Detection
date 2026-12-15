# TODO ledger - services/anomaly (Phase 2 scaffold)

E2 policy: every field the parent section 4.5 / Phase 1 section 4.2
schemas do not carry is recorded here and typed as an explicit scaffold
output - never guessed silently into a parent schema. Categories:
**real parent-schema gap** | **deferred scope note** | **invented-field
workaround**. As of Phase 2 exit: 11 real gaps, 8 deferred notes,
**0 invented-field workarounds**.

## Real parent-schema gaps

Fields this module emits that parent section 4.5 (candidate record /
scores block) and Phase 1 section 4.2 do not define. Each is a typed
output of the scaffold, not a schema change; the parent documents must
not be modified in Phase 2 (F5), so these need a spec revision before
production.

1. **Per-score uncertainty.** Section 4.5's `scores` block carries
   `real_probability`, `anomaly_score`, `ood_score`, `priority`,
   `score_semantics_version` - no uncertainty field. The scaffold emits
   `uncertainty: {real_probability, anomaly_score, ood_score}` (each
   adapter's own uncertainty estimate). Gap: the schema has no place
   for it.
2. **conformal_set for real_probability.** Section 4.5 carries
   conformal sets only inside `provisional_classification` (a different
   module's output); the `scores` block has no conformal_set field. The
   scaffold emits `conformal_set` (task R3) as a top-level typed output.
3. **embedding_reference_uri + neighbors.** Parent section 3.4 requires
   "embedding reference" as a module output, but section 4.5 carries no
   embedding field. The scaffold emits
   `embedding_reference_uri` (`fixture:<path>#<hash>`) and the top-k
   `neighbors` list (task R5).
4. **feature_hash / model_versions / config_hash in the emitted
   result.** Section 4.7's `candidate_assertions` carries `evidence_hash
   char(64)`, but the scores block does not carry a feature hash, and
   no section carries per-run model versions or the config hash. The
   scaffold emits all three (tasks R4/R6/R10) so an abstained or scored
   run is reproducible. `evidence_hash` is the closest parent anchor;
   whether it maps to `feature_hash` is a spec question.
5. **known_but_anomalous.** Named in parent section 3.6 ("may route
   unusual known objects to science review") with no section 4.5 field
   and no numeric definition. Fills triage TODO item 2. The scaffold's
   definition (crossmatch p >= 0.995 AND anomaly_score >= 0.5, both
   config-driven) is provisional.
6. **crowded_field_ambiguity.** Named in parent section 3.6's penalty
   list with no section 4.5 field and no numeric definition. Fills
   triage TODO item 3. The scaffold's definition (local_density >
   config density_threshold 0.60, tri-state with None for
   unavailable) is provisional.
7. **priority_inputs C/R/U/F/E.** Parent section 3.6's priority formula
   consumes C/R/U/F/E; section 4.5 carries no fields for them and the
   upstream producer is undefined in the Phase 1 documentation (triage
   TODO item 1). The scaffold emits the block (field-for-field triage
   `PriorityInputs`) with the documented three-step resolution
   (fixture -> features -> config defaults).
8. **local_density provenance.** `crowded_field_ambiguity` needs a
   neighborhood density; no section 4.2/4.5 field carries it and no
   upstream module computes it. The scaffold consumes it as an optional
   detection input (`local_density`, null -> tri-state None).
9. **CORRUPT_TENSOR feature_hash exception.** Task R6 says abstentions
   preserve feature_hash, but Appendix B.3 forbids NaN/Inf in canonical
   payloads, so on CORRUPT_TENSOR the hash is *undefined*, not merely
   absent. Documented exception: `feature_hash: null` only for
   CORRUPT_TENSOR; model_versions and config_hash are preserved on all
   four abstention paths.
10. **"Required field" definition for CORRUPT_TENSOR.** Task R6 lists
    "missing required fields, wrong shape, or schema validation
    failure" as CORRUPT_TENSOR triggers, but no parent section defines
    which feature-vector fields are required. The scaffold's documented
    interpretation: every feature declared in the config's
    `feature_bounds` is required (absent or non-numeric ->
    CORRUPT_TENSOR), and every `required_feature_groups` entry must be
    a mapping (wrong shape -> CORRUPT_TENSOR). A whole missing group
    remains INSUFFICIENT_INPUT (AC1 lists it separately), and the
    schema check runs after the group check for that reason. Config-
    driven: adding a bound makes that field required. Recorded per E2
    because the parent docs do not define the term.
11. **Crossmatch contract subset.** This module consumes only
    `crossmatch_result.known_object_probability` (task R7). The full
    crossmatch result contract is triage's input, not this module's;
    section 4.5 carries `known_object_probability` on the candidate but
    does not define how the anomaly module should receive crossmatch
    output. The scaffold takes it as an optional detection-fixture
    field.

## Deferred scope notes

Not gaps - explicitly out of Phase 2 scope (task SCOPE / "WHAT NOT TO
DO"), recorded so they are not forgotten.

1. **No model training.** Fixture-backed adapters only. Phase 1 spec
   section 3 pins one versioned real/bogus model ("not the parent
   five-member ensemble") and one isolation forest (500 trees, 128
   engineered features); real artifacts arrive with a later phase's
   training data and compute.
2. **No pixels, no catalogs.** Cutout descriptors are inputs; the
   module never reads image data and never queries a catalog.
3. **No persistence, no Kafka, no API endpoints.** Phase 1 scope
   prohibition; results are emitted to stdout only.
4. **Provisional numeric values (Appendix B.6).** calibration.alpha
   0.05, density_threshold 0.60, known_probability_min 0.995,
   anomaly_min 0.50, feature bounds, priority defaults 0.5, seed
   20261215 - all require astronomer approval before production.
   Calibration owner: "H. Dewmina (provisional; astronomer approval
   required before production)".
5. **Embedding space is a 4-D fixture.** The reference space is a
   scaffold stand-in; real embeddings arrive with the real models.
   Length-mismatched references are skipped (distance undefined).
6. **Exoplanet transit track (MAST/Lightkurve) not in this module.**
   The anomaly scaffold scores generic detection feature vectors; the
   transit track is a separate later workstream.
7. **Score combination rule is a scaffold identity.** `score_semantics_
   version` pins the rule version, but the Phase 2 rule simply projects
   the three model scores; no stacking/calibration-blend logic exists
   yet (that arrives with the real models).
8. **No GPU-nondeterminism handling.** Parent section 3.4 names GPU
   nondeterminism as a failure mode; the scaffold is CPU/fixture-only,
   and deterministic replay is guaranteed by the canonical feature hash
   instead. Real-model determinism policy is deferred.

## Invented-field workarounds

**None.** Every field beyond the parent section 4.5 schema is declared
above as a typed scaffold output (E2), typed in `models.py` with its
provenance, and tested. No parent schema field was renamed, repurposed,
or guessed into existence.