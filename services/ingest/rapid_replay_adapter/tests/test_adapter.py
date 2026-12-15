"""End-to-end replay adapter tests against the synthetic fixtures.

Acceptance coverage:
- the valid fixture produces one schema-valid normalized record carrying
  `idempotency_key`, `payload_sha256`, `source_id`, `source_product_id`,
  and `native_schema_id`;
- all four poison classes quarantine safely: malformed JSON, unknown schema
  version, missing product, missing required field;
- deterministic IDs are stable across runs;
- resume skips already-processed files and reset clears state.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rapid_replay_adapter.__main__ import main as cli_main
from rapid_replay_adapter.adapter import RapidReplayAdapter
from rapid_replay_adapter.config import AdapterConfig
from rapid_replay_adapter.schema import SchemaContract

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = PACKAGE_ROOT / "tests" / "fixtures"
SCHEMA_PATH = (
    PACKAGE_ROOT / "src" / "rapid_replay_adapter" / "schemas" / "astra.alert.normalized.v1.avsc"
)
PINNED_SHA256 = "bd2cde46e23bbbd6f065cab3c2c7e6db479a966c47db5f9c94790ec9480674d2"


def write_config(tmp_path: Path, *, replay_dir: Path = FIXTURES) -> Path:
    """Write a complete replay-mode YAML config and return its path."""

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "\n".join(
            [
                "source_id: roman_rapid",
                "mode: replay",
                "native_schema_id: rapid-replay-synthetic-v1",
                "adapter_version: 0.1.0",
                "normalization_version: phase1-replay-v1",
                f"schema_path: {SCHEMA_PATH.as_posix()}",
                f"expected_schema_sha256: {PINNED_SHA256}",
                f"replay_dir: {replay_dir.as_posix()}",
                f"quarantine_dir: {(tmp_path / 'quarantine').as_posix()}",
                f"output_dir: {(tmp_path / 'output').as_posix()}",
                f"checkpoint_path: {(tmp_path / 'checkpoint.json').as_posix()}",
                "code_commit: phase1-scaffold-pending",
                "container_digest: phase1-scaffold-pending",
                "required_product_kinds: [SCIENCE, REFERENCE, DIFFERENCE]",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return config_path


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture()
def config(tmp_path: Path) -> AdapterConfig:
    return AdapterConfig.from_yaml(write_config(tmp_path))


async def test_full_replay_quarantines_all_four_poison_classes(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    result = await adapter.run(config.replay_dir, reset=True)

    assert result.valid_records == 1
    assert result.quarantined_records == 4
    assert result.reasons == {
        "MALFORMED_JSON": 1,
        "UNKNOWN_SCHEMA_VERSION": 1,
        "MISSING_PRODUCT": 1,
        "MISSING_REQUIRED_FIELD": 1,
    }

    records = load_jsonl(config.output_records_path)
    assert len(records) == 1

    quarantine = load_jsonl(config.quarantine_records_path)
    assert len(quarantine) == 4
    reasons = {entry["reason_code"] for entry in quarantine}
    assert reasons == {
        "MALFORMED_JSON",
        "UNKNOWN_SCHEMA_VERSION",
        "MISSING_PRODUCT",
        "MISSING_REQUIRED_FIELD",
    }
    for entry in quarantine:
        assert entry["schema_version"] == "astra.quarantine.replay.v1"
        assert entry["detail"]  # sanitized, non-empty
        assert "\n" not in entry["detail"]


async def test_normalized_record_carries_required_fields_and_validates(
    config: AdapterConfig,
) -> None:
    adapter = RapidReplayAdapter(config)
    await adapter.run(config.replay_dir, reset=True)

    record = load_jsonl(config.output_records_path)[0]
    for field in (
        "idempotency_key",
        "payload_sha256",
        "source_id",
        "source_product_id",
        "native_schema_id",
        "triggering_detection_id",
        "event_id",
    ):
        assert record[field], f"{field} must be present and non-empty"
    assert record["source_id"] == "roman_rapid"
    assert record["source_product_id"] == "roman-rapid-replay-000001"
    assert record["native_schema_id"] == "rapid-replay-synthetic-v1"

    contract = SchemaContract.load(SCHEMA_PATH, PINNED_SHA256)
    assert contract.is_valid(record)


async def test_deterministic_ids_stable_across_runs(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    await adapter.run(config.replay_dir, reset=True)
    first = load_jsonl(config.output_records_path)[0]

    await adapter.run(config.replay_dir, reset=True)
    second = load_jsonl(config.output_records_path)[0]

    assert first["triggering_detection_id"] == second["triggering_detection_id"]
    assert first["idempotency_key"] == second["idempotency_key"]
    assert first["payload_sha256"] == second["payload_sha256"]


async def test_resume_skips_processed_files(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    first = await adapter.run(config.replay_dir, reset=True)
    assert first.valid_records == 1

    second = await adapter.run(config.replay_dir, resume=True)
    assert second.valid_records == 0
    assert second.quarantined_records == 0
    assert second.skipped_records == 5  # every fixture file already processed

    # Output must not grow on a no-op resume.
    assert len(load_jsonl(config.output_records_path)) == 1


async def test_reset_clears_checkpoint_and_outputs(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    await adapter.run(config.replay_dir, reset=True)
    assert config.checkpoint_path.is_file()

    # Simulate stale state, then reset must remove it before replaying.
    config.checkpoint_path.write_text('{"version": "stale"}', encoding="utf-8")
    adapter = RapidReplayAdapter(config)
    result = await adapter.run(config.replay_dir, reset=True)
    assert result.valid_records == 1
    assert result.quarantined_records == 4
    assert len(load_jsonl(config.output_records_path)) == 1


async def test_health_reports_schema_fingerprint(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    health = await adapter.health()
    assert health["healthy"] is True
    assert health["source_id"] == "roman_rapid"
    assert health["schema_sha256"] == PINNED_SHA256
    assert health["schema_name"] == "NormalizedAlert"


async def test_discover_yields_all_fixtures_in_lexical_order(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    descriptors = [descriptor async for descriptor in adapter.discover()]
    names = [descriptor.path.name for descriptor in descriptors]
    assert names == sorted(names)
    assert names == [
        "malformed_json.json",
        "missing_product.json",
        "missing_required_field.json",
        "unknown_schema_version.json",
        "valid_alert.json",
    ]
    for descriptor in descriptors:
        assert descriptor.sha256
        assert descriptor.size_bytes > 0


def test_cli_returns_zero_and_prints_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config_path = write_config(tmp_path)
    exit_code = cli_main(["--config", str(config_path), "--reset", "--summary-only"])
    captured = capsys.readouterr()
    assert exit_code == 0
    summary = json.loads(captured.out)
    assert summary["valid_records"] == 1
    assert summary["quarantined_records"] == 4
    assert set(summary["reasons"]) == {
        "MALFORMED_JSON",
        "UNKNOWN_SCHEMA_VERSION",
        "MISSING_PRODUCT",
        "MISSING_REQUIRED_FIELD",
    }


def test_cli_rejects_missing_replay_directory(tmp_path: Path) -> None:
    config_path = write_config(tmp_path)
    exit_code = cli_main(
        ["--config", str(config_path), "--replay-dir", str(tmp_path / "absent")]
    )
    assert exit_code == 2