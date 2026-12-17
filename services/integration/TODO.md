# services/integration - TODO / gap register

Task R11 categorization. Every entry is one of:

- **real parent-schema gap** - a mismatch between what a module emits and
  what the next module, the §4.5 record, or the web zod schema expects,
  with no clean Phase 1 resolution.
- **deferred scope note** - an intentional Phase 1 simplification.
- **invented-field workaround** - a field invented to paper over a gap.

**Invented-field workarounds: 0** (task AC8). Every non-direct row in
`out/compatibility_report.md` references one of the anchors below
(`gap-N` / `deferred-N`); `tests/test_compatibility.py` checks every
reference resolves here.

## Real parent-schema gaps

**gap-1**: `priority_inputs` / `queue_tier` / `config_hash` have no §4.5
home (known from the web TODO). Carried in the candidate `extension`
block with the exact module field names; the web zod extension contract
validates the three-key subset.

**gap-2**: `candidate_id` format. Parent §5.3 wants uuid candidate ids;
the web mocks use string ids (`candidate_1`...). The integration record
uses a pinned UUIDv5 derivation (namespace `NAMESPACE_OID`, prefix
`astra-integration:candidate:v1:` + detection_id) - deterministic across
runs, which also lets the committed catalog fixtures (keyed by
`<catalog>_<candidate_id>.json`) match the runtime id.

**gap-3**: `evidence_state` inside the §4.5 `crossmatch` block. §4.5 does
not define it there (web TODO item 4); crossmatch emits it and triage
consumes it, so the bridge keeps it in the block AND duplicates it at top
level as the Phase 1 §4.2 evidence-state field.

**gap-4**: anomaly's binary conformal set (`REAL`/`ARTIFACT`) has no §4.5
home (web TODO item 9). Carried in `extension.anomaly_conformal_set`;
the remaining ScoreResult extras (uncertainty, neighbors,
embedding_reference_uri, priority_input_source) travel in the bundle.

**gap-5**: §4.5 `provenance.model_versions` expects
`{real_bogus, anomaly, classifier}`; anomaly emits
`{real_bogus, anomaly, ood}`. `ood` has no §4.5 home (kept in
`extension.model_versions`, exact module names); `classifier` is mapped
to the deferred placeholder `"provisional-classifier-deferred"`.

**gap-6**: `provenance.code_commit` / `container_digest` require a
deployment pipeline that does not exist in Phase 1. Documented zero
placeholders (`"0"*40`, `"sha256:" + "0"*64`); `run_id`,
`model_versions`, `policy_version` are real.

**gap-7**: `evidence.cutout_manifest_uri` - no cutout product exists in
Phase 1 (the web SVG cutouts are a frontend mock). Placeholder URI
`memory://astra-evidence/<candidate_id>/cutouts.json`; `feature_uri` and
`replay_manifest_uri` are the real diffextract URIs.

**gap-8**: the provisional classifier is NOT implemented in Phase 1
(PHASE1_SPECIFICATION Appendix A). `provisional_classification` is an
honest `UNKNOWN`/abstained placeholder (`confidence: 0.0`,
`abstained: true`), never a fabricated score.

**gap-9**: `internal_designation` - the designation tool is out of Phase
1 scope (web TODO item 15). Provisional deterministic derivation:
`ASTRA-2026-` + 6 digits from sha256(detection_id).

**gap-10**: `detection_summary.survey` value divergence. The real module
emits `"ROMAN-SIM"` (diffextract extension block); the web MOCKS used the
literal `"ROMAN_SIMULATED"`. Value-level divergence, not a field-name
mismatch - the real module value wins in the integration record.

**gap-11**: the web zod `extension` schema carries only
`{queue_tier, priority_inputs, config_hash}`. The integration extension
adds documented extras (exact module field names); zod strips unknown
keys on parse, so the record passes validation. A schema extension is
deferred to a future web revision.

**gap-12**: adapter -> diffextract boundary NOT wired.
`rapid_replay_adapter` fixtures carry normalized alert packets
(`.json`/`.jsonl`, `astra.alert.normalized.v1`), not FITS cutouts - 0
`.fits` files exist in the ingest tree (verified 2026-12-16). The chain
therefore starts at diffextract. Task SCOPE: do NOT fabricate FITS
exposures just to fake the boundary.

**gap-13**: crossmatch emits `catalog_results[].hypothesis: null` on
NO_MATCH rows; the web zod schema's `.optional()` rejects explicit null
(`string | undefined`). The bridge drops null-valued optional keys
(`hypothesis`, `identity_tier`, `posterior`) - semantics-preserving
(absent == no hypothesis). The web mocks' null hypothesis never hit
`candidateSchema` because catalog matches load outside record
validation. Discovered by the real zod run (first E2E execution).

## Deferred scope notes

**deferred-1**: bridge feature synthesis simplifications - `sharpness`
(axis-ratio proxy), `fwhm_arcsec` (2 * a_arcsec approximation),
`amplitude` (log10-scaled to fit the configured [0, 10] bound).
Documented approximations, not engineered features.

**deferred-2**: synthetic light curve - seeded perturbation (+-5% flux
scaling + seeded gaussian noise) of the committed baseline template,
keyed by detection_id. No real light-curve product exists in Phase 1.

**deferred-3**: model-fixture injection - the realbogus/anomaly/ood
fixture scores (0.97/0.85/0.15) are synthesized scenario values, not
calibrated outputs. Appendix B.6 calibration-owner sign-off pending.

**deferred-4**: catalog fixture fabrication - the no-match scenario
fixtures are synthetic (integration-owned). crossmatch's own fixtures
remain authoritative in its tests.

**deferred-5**: single-exposure aggregation - `independent_exposures: 1`,
`snr_by_exposure: [snr]`, `combined_snr: snr` (one detection -> one
exposure in this chain). Multi-exposure aggregation happens at event
level in a later phase.

**deferred-6**: single-pass chain - anomaly runs BEFORE crossmatch (task
chain order), so `known_but_anomalous` stays False in this pass. A
two-pass refinement (re-score anomaly after crossmatch) is deferred.

**deferred-7**: no persistence, no Kafka, no APIs (task R7). In-memory
pipeline + `out/` artifacts only.

**deferred-8**: one detection per candidate - the first detection is the
primary; multi-detection batching into one event/candidate is deferred.

**deferred-9**: fixed run clock (`run_clock` in config) for byte-
reproducible artifacts. Production runs use the real time.

## Phase 2 validation additions (2026-12-16)

New findings from the catalog-completeness + concurrency/recovery stress
tests (task R2/R3), categorized per the register above. No invented-field
workarounds were introduced (count stays 0).

**deferred-10**: stress-test finding - the task's expected assertion
`required_queries_terminal == False` for a QUERY_FAILED catalog contradicts
both crossmatch and parent §3.7: QUERY_FAILED is a TERMINAL coverage state
(TERMINAL_COVERAGE_STATES = every state except NOT_QUERIED; adapter_protocol
docstring: "QUERY_FAILED is terminal but blocks unidentified eligibility").
The blocking semantics are enforced via evidence_state (QUERY_FAILED) +
eligibility condition 2 + triage routing step 3, NOT via the terminal flag.
`tests/test_catalog_completeness.py::test_scenario_1_query_failed` asserts
the module's actual behavior; the finding is recorded here, not "fixed".

**deferred-11**: stress-test finding - MASKED_OR_SHALLOW gets no special
treatment in crossmatch tiers.py: it is terminal + non-informative
(coverage-utility weight only). It blocks crossmatch's own eligibility
condition 3 (scaffold: any MASKED_OR_SHALLOW blocks), but triage re-checks
its own six thresholds and does not consume crossmatch's eligibility
evaluation, so a masked catalog with utility >= floor still routes to
PENDING_REVIEW (the single-exposure chain is ineligible regardless).
Documented in test_catalog_completeness.py scenario 3.

**deferred-12**: the assembled §4.5 record's `evidence_retry_count` (0)
and `evidence_last_attempt_at` (run clock) are the record's own Phase 1
single-pass values; they do not echo a triage input's synthetic cap values
used by the recovery stress tests. The persistence layer (later phase)
owns carrying retry/attempt state onto the record.

**Change made during Phase 2 validation (not a gap)**:
`src/integration/bridges/to_candidate.py` - `evidence_stale_reason` was
hardcoded `None`; an EVIDENCE_STALE record now carries triage's own
`transition_reason` (the §4.2 field exists for exactly this). Found by the
R3.5 chain-recovery stress test; behavior-preserving for every non-stale
scenario (existing tests unchanged and green).

## Phase 2 Option A resolutions (2026-12-16)

The parent §4.5/§4.1 revision (Appendix C of
ASTRA_Implementation_Architecture.md) closes or specifies the gaps below.
Original entries above are kept verbatim; this section records the
disposition. Gap-8 (provisional classifier) remains deferred - its
implementation is Phase 2+ work; the revision specifies the placeholder
contract.

- **gap-1**: RESOLVED in parent §4.5 revision note 2 (extension contract
  normative; priority_inputs/queue_tier/config_hash homes specified).
- **gap-2**: RESOLVED in parent §4.1 new bullet (candidate_id uuid
  normative; string ids are display aliases; the integration's pinned
  UUIDv5 derivation is the documented Phase 1 derivation).
- **gap-3**: RESOLVED as documented duplication in parent §4.5 revision
  note 3 (§4.2 top level normative; the crossmatch-block copy is
  deliberate, same value).
- **gap-4**: RESOLVED in parent §4.5 revision note 2
  (anomaly_conformal_set is a normative optional extension key).
- **gap-5**: RESOLVED in parent §4.5 revision note 6
  (provenance.model_versions carries ood optional; extension.model_versions
  keeps the exact anomaly triple; classifier placeholder contract
  specified).
- **gap-6**: RESOLVED in parent §4.2 ownership note (zero placeholders
  documented until the §7.1 deployment pipeline).
- **gap-7**: RESOLVED as product-specified in parent §4.5 revision note 8
  (cutout manifest JSON of triplets; implementation deferred to the
  evidence-persistence phase; the placeholder stays documented).
- **gap-8**: DEFERRED (unchanged) - provisional classifier implementation
  is Phase 2+ work; the placeholder contract is now specified in parent
  §4.5 revision note 6.
- **gap-9**: RESOLVED in parent §4.5 revision note 7 (§9.2 naming tool is
  the normative source; the provisional derivation is documented as the
  Phase 1 scaffold behavior).
- **gap-10**: RESOLVED in parent §4.5 revision note 5 (ROMAN-SIM
  normative; ROMAN_SIMULATED retired as a display alias).
- **gap-11**: RESOLVED in parent §4.5 revision note 2 + the web zod
  extension schema extended to the full 13-key contract (Step 2.2).
- **gap-12**: SPECIFIED in PHASE2_FITS_BRIDGE_SCOPE.md (design/scope note;
  implementation is Phase 2 engineering - not done in this phase).
- **gap-13**: RESOLVED in parent §4.5 revision note 4 (optional-and-omitted,
  never null; zod already aligned; the bridge's omission behavior is now
  normative).

## Phase 2 FITS bridge notes (2026-12-16)

**deferred-13**: the adapter's cutout products are referenced in a
companion manifest JSON (`cutout_manifest.json`), NOT inside the normalized
alert envelope. The pinned parent Avro contract
(`astra.alert.normalized.v1`) is unchanged by the bridge; if the parent
later wants product references inside the envelope, the Avro contract needs
a version bump + migration (the adapter's `expected_schema_sha256` pin
follows the contract). The companion-manifest choice keeps Phase 1
text-push-safe and schema-stable.

**deferred-14**: cutout headers carry the packet's observation values
verbatim (`SURVEY=ROMAN_SIMULATED` from the synthetic packet); the candidate
record's `detection_summary.survey` comes from diffextract's engine config
(`ROMAN-SIM`), so there is NO record-level vocabulary divergence - the
header value is provenance only. Noted for the survey-vocabulary revision
(parent §4.5 revision note 5) when real packets arrive.

**Bridge implementation note**: step 0 (`chain_entry: adapter`) runs the
adapter as a subprocess with a wiring-override config under
`out/adapter_step0/`, bridges its manifest to ExposureInputs via diffextract's
OWN loader (sha256-verified; `bridges/adapter_to_diffextract.py`), and feeds
the FIRST alert's paired cutouts to diffextract (multi-alert batching stays
deferred-8). Baseline (`diffextract_fixture`) behavior is unchanged; 61
integration tests green (56 existing + 5 new).


## CI determinism fix (2026-12-17)

**Root cause (CI run #6, commit 144bbc3f):** `test_determinism_pinned_hashes`
computed `evidence_hash 449f7308...` on the Linux runner vs the pinned
`fe4db48e...` (Windows). The evidence payload hashes
`CrossMatchResult.to_dict()`, whose `query_manifest_uri` is built by
`crossmatch/fixture_uri.py` from `Path(__file__)`-derived anchors. From the
repo source tree those anchors resolve repo-root-relative; from a venv WHEEL
they resolve against the venv location - and on Linux (site-packages sits one
directory deeper, `.venv/lib/pythonX.Y/site-packages`) BOTH anchors miss, so
the ABSOLUTE checkout path leaked into the URI. Windows happened to get a
relative form (its venv anchors landed on `services/integration`), so the two
OSes hashed different payloads.

**Fix (integration-side, this package):** `bridges/to_candidate.py` now builds
the evidence payload through `build_evidence_payload()`, which canonicalizes
every catalog row's `query_manifest_uri` via `canonical_fixture_uri()`:
absolute remainders (drive letter or leading slash) are reduced to the stable
tail beginning at the last `fixtures/` component (separators normalized to
POSIX first). Relative remainders pass through unchanged - so the Windows
payload (and the pinned `fe4db48e...`) is untouched, and Linux collapses onto
the same string. Only the HASH payload is canonicalized; the stored candidate
record keeps crossmatch's display form.

**Regression test:**
`tests/test_pipeline_e2e.py::test_evidence_payload_fixture_uri_canonical_machine_invariant`
asserts all four machine/checkout forms of one fixture URI collapse to a
single string and the built payload carries no backslash / drive letter /
absolute path.

**Upstream note (crossmatch, not changed here):** `fixture_uri.py`'s
`__file__`-derived anchors are wheel-fragile. The integration-side
canonicalization makes the evidence hash immune to it; a cleaner upstream fix
(anchors that survive site-packages installation) would belong in
`services/crossmatch/src/crossmatch/fixture_uri.py`.
