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
