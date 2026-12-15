"""Avro contract tests for `astra.alert.normalized.v1.avsc`."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from rapid_replay_adapter.schema import SchemaContract, SchemaContractError

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = (
    PACKAGE_ROOT / "src" / "rapid_replay_adapter" / "schemas" / "astra.alert.normalized.v1.avsc"
)
PINNED_SHA256 = "bd2cde46e23bbbd6f065cab3c2c7e6db479a966c47db5f9c94790ec9480674d2"


def minimal_record() -> dict:
    """A complete, schema-valid normalized alert record."""

    payload_sha = "b" * 64
    return {
        "schema_version": "astra.alert.normalized.v1",
        "event_id": str(uuid.uuid4()),
        "event_type": "ALERT_NORMALIZED",
        "occurred_at": 1797206400000,
        "received_at": 1797206400000,
        "run_id": str(uuid.uuid4()),
        "causation_id": None,
        "trace_id": "trace-000001",
        "idempotency_key": "a" * 64,
        "payload_sha256": payload_sha,
        "source_id": "roman_rapid",
        "source_product_id": "roman-rapid-replay-000001",
        "native_schema_id": "rapid-replay-synthetic-v1",
        "native_cursor": None,
        "observation": {
            "survey": "ROMAN_SIMULATED",
            "exposure_id": "SIM-WFI-000001",
            "detector_id": "SCA01",
            "filter_id": "F158",
            "bandpass_version": "roman-sim-1",
            "mjd_start": 61001.0,
            "mjd_mid": 61001.002083333,
            "mjd_end": 61001.004166666,
            "time_scale": "TDB",
            "observer_location": "ROMAN_WFI_REPLAY",
            "zeropoint_ab": 25.0,
            "difference_sign": "science_minus_reference",
        },
        "triggering_detection_id": str(uuid.uuid4()),
        "products": [
            {
                "kind": "SCIENCE",
                "uri": "replay://fixtures/roman/000001/science.fits",
                "version_id": "science-v1",
                "sha256": "c" * 64,
                "media_type": "application/fits",
            }
        ],
        "provenance": {
            "adapter_version": "0.1.0",
            "normalization_version": "phase1-replay-v1",
            "code_commit": "phase1-scaffold-pending",
            "container_digest": "phase1-scaffold-pending",
            "config_hash": "d" * 64,
            "raw_manifest_uri": f"replay://raw/{payload_sha}",
        },
        "native_attributes": {"native_detection_id": "rapid-synthetic-det-000001"},
    }


def test_loads_pinned_schema() -> None:
    contract = SchemaContract.load(SCHEMA_PATH, PINNED_SHA256)
    assert contract.name == "NormalizedAlert"
    assert contract.namespace == "astra.alert.v1"
    assert contract.sha256 == PINNED_SHA256


def test_fingerprint_mismatch_is_rejected() -> None:
    with pytest.raises(SchemaContractError, match="fingerprint mismatch"):
        SchemaContract.load(SCHEMA_PATH, "0" * 64)


def test_missing_schema_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SchemaContractError, match="not found"):
        SchemaContract.load(tmp_path / "absent.avsc")


def test_non_json_schema_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.avsc"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(SchemaContractError, match="not valid JSON"):
        SchemaContract.load(bad)


def test_non_record_root_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "array.avsc"
    bad.write_text("[]", encoding="utf-8")
    with pytest.raises(SchemaContractError, match="record"):
        SchemaContract.load(bad)


def test_valid_record_passes() -> None:
    contract = SchemaContract.load(SCHEMA_PATH)
    assert contract.is_valid(minimal_record())
    contract.validate(minimal_record())  # must not raise


def test_missing_required_field_fails() -> None:
    contract = SchemaContract.load(SCHEMA_PATH)
    record = minimal_record()
    del record["source_id"]
    assert not contract.is_valid(record)
    with pytest.raises(SchemaContractError, match="failed Avro validation"):
        contract.validate(record)


def test_unknown_enum_symbol_fails() -> None:
    contract = SchemaContract.load(SCHEMA_PATH)
    record = minimal_record()
    record["observation"]["time_scale"] = "MARS"
    assert not contract.is_valid(record)


def test_wrong_type_fails() -> None:
    contract = SchemaContract.load(SCHEMA_PATH)
    record = minimal_record()
    record["occurred_at"] = "not-a-timestamp"
    assert not contract.is_valid(record)