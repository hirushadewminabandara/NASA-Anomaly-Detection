# RAPID Replay Adapter

Deterministic, offline replay adapter for the ASTRA Phase 1 Roman RAPID ingestion path. It implements the parent `DataSource` shape (`discover`, `fetch`, `validate`, `checkpoint`, `restore`, `health`) against a configured directory of synthetic archived alerts. It does **not** connect to Kafka, PostgreSQL, MAST, IRSA, or a live RAPID stream.

## Scope

- Reads `.json` (one object or a top-level array) and `.jsonl` replay packets.
- Validates the synthetic native packet with Pydantic.
- Normalizes packets to the verbatim parent `astra.alert.normalized.v1.avsc` contract.
- Produces deterministic `triggering_detection_id` and `idempotency_key`.
- Quarantines malformed JSON, unknown schema versions, missing products, and missing required fields.
- Persists an atomic JSON checkpoint and supports resume.
- Provides the parent-style full-jitter retry decorator for future network calls.
- Phase 2 FITS bridge (Option A): emits deterministic science+reference FITS cutout products per normalized alert, referenced (URI + sha256 + header contract) in the companion `cutout_manifest.json` - the pinned parent Avro contract is unchanged (pixels never enter the envelope; parent §4.1).

### Phase 2 FITS bridge cutouts (Option A)

Each valid alert produces two deterministic FITS cutouts (science with an
injected Gaussian source, reference noise-only; 128x128 float32) plus a
companion `cutout_manifest.json` (per-alert entries: triggering_detection_id,
product URIs, sha256, header contract `HDRVER=astra-cutout-v1`, provenance
keys SPID/NID/CKIN). The manifest is the bridge contract consumed by
`services/integration/src/integration/bridges/adapter_to_diffextract.py`
(sha256-verified); no DIFFERENCE product is emitted (resolved default Q4 -
diffextract computes the difference, parent §3.4). Config keys: `cutout_dir`
(default `<output_dir>/cutouts`), `cutout_shape_pix` (32..128), `emit_cutouts`.
Committed fixtures: `tests/fixtures/cutouts/` - regenerate byte-identically
with `uv run python scripts/regenerate_cutouts.py`. Design and resolved
defaults: `PHASE2_FITS_BRIDGE_SCOPE.md` (repo root).

## Install in a fresh environment

```bash
cd "E:/AI PROJECT/NASA/services/ingest/rapid_replay_adapter"
python -m venv .venv
.venv/Scripts/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

On Linux/macOS, activate with `source .venv/bin/activate`.

## Test

```bash
pytest
```

The tests need no external services. They cover valid normalization, all four poison classes, schema validation, deterministic IDs, checkpoint round-trip, and retry behavior.

## Run

```bash
python -m rapid_replay_adapter --help
python -m rapid_replay_adapter --config config.example.yaml --replay-dir tests/fixtures/
```

The first command prints usage. The second processes the fixtures and prints a JSON summary, then the output, quarantine, and checkpoint paths. Use `--reset` to remove the local checkpoint, quarantine, and normalized output before a clean replay.

## Configuration

All paths and provenance values are configured in YAML. Relative paths resolve against the YAML file's directory. The example pins the extracted Avro schema's SHA-256, so a modified schema file is rejected before processing.

## Design choices

- **Pydantic** validates the configuration and synthetic native contract because it gives explicit field-level errors and rejects unknown fields. This is important while the real RAPID schema remains unstable.
- **Dataclasses** represent internal `RawProduct`, descriptors, and checkpoint state because they are immutable transfer values and do not need nested validation.
- **Fastavro** is used only to parse and strictly validate the parent Avro contract.
- Replay mode uses the native `occurred_at` value for both `occurred_at` and `received_at`; this is a replay-only limitation recorded in `TODO.md`.
- No live RAPID field mapping is guessed. Real native mappings are listed as gaps and remain blocked until supplied.
