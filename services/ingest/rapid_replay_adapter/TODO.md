# Schema and contract gaps discovered during implementation

1. **Real archived RAPID native schema is unresolved.** The adapter validates a deliberately named synthetic contract, `rapid-replay-synthetic-v1`. Real archived RAPID field names, product URI patterns, schema-version values, and schema fingerprint authority are not supplied by the parent architecture. Live ingestion remains blocked until those mappings are provided and contract-tested.

2. **Parent normalized alert has no explicit `native_detection_id`.** Parent §4.1 requires a deterministic UUIDv5 over `source_id + source_product_id + native_detection_id + normalization_version`, but parent §4.2 does not include a native detection-ID field. The adapter computes the UUID and preserves the native ID in `native_attributes["native_detection_id"]` for replay only. Upstream must decide whether the normalized schema needs an explicit field; this package does not add one.

3. **Replay receipt timestamp is not independently defined.** Parent §4.2 requires both `occurred_at` and `received_at`. Replay mode has no provider receipt time, so the adapter uses the native `occurred_at` for both. A live adapter must supply the real receipt time; this replay-only substitution must not be reused outside replay.

4. **Parent §4.2 has no raw manifest URI field-level source.** The schema requires `provenance.raw_manifest_uri`, but the parent does not define its URI scheme for local replay. The adapter uses deterministic `replay://raw/<payload_sha256>` references. A storage contract owner should approve or replace this scheme.

5. **Parent §4.2 requires `code_commit` and `container_digest`, but Phase 1 scaffold packaging is not yet committed or built.** `config.example.yaml` uses `phase1-scaffold-pending`. CI must replace these with an exact commit and OCI digest before the adapter is considered release evidence.

6. **Synthetic product references are not byte-verified.** The adapter validates product reference shape and required kinds, but does not open or hash product files because FITS/cutout loading belongs to the next science module. Product URI and SHA-256 truth must be validated downstream.

7. **UUID namespace is URL-based and deterministic, but not centrally registered.** UUIDv5 names use `uuid.NAMESPACE_URL` with an `astra://...` name. The parent does not define an ASTRA namespace registry entry. This is deterministic for Phase 1 but should be standardized before cross-service identity is relied upon.

## Phase 2 FITS bridge status (2026-12-16)

The adapter now emits deterministic science+reference FITS cutout products
per normalized alert (`src/rapid_replay_adapter/cutouts.py`), referenced in
the companion `cutout_manifest.json` (URI + sha256 + header contract
`HDRVER=astra-cutout-v1`). The pinned parent Avro contract is unchanged.
Committed fixtures: `tests/fixtures/cutouts/` (2 x 69,120 B, regenerable
byte-identically via `scripts/regenerate_cutouts.py`). Tests:
`tests/test_cutouts.py` (5 new; the 39 original tests unchanged and green).
No new contract gaps: items 1-7 above stand. Item 6 (product references
not byte-verified) is now partially addressed DOWNSTREAM: the integration
bridge verifies every cutout sha256 before loading
(`services/integration/src/integration/bridges/adapter_to_diffextract.py`);
the adapter itself still does not open product bytes (replay mode).
