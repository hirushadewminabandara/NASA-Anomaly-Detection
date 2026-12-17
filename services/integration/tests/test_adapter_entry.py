"""Phase 2 FITS bridge (Option A): integration step 0 tests.

Covers (task Step 2.3):
- the adapter-entry chain runs end-to-end (adapter subprocess -> cutout
  manifest -> diffextract's OWN loader -> anomaly -> crossmatch -> triage
  -> zod-valid candidate record);
- the clean/empty path (no valid alerts -> documented empty outcome);
- the bridge unit contract (manifest -> paired ExposureInputs, sha256
  integrity verified, typed errors);
- config validation (an invalid chain_entry lists every problem, E2
  discipline).

The baseline (diffextract_fixture) path is unchanged and stays covered by
the existing 56 tests.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

from integration.bridges.adapter_to_diffextract import BridgeError, load_alert_exposures
from integration.config import IntegrationConfig, IntegrationConfigError, load_config
from integration.pipeline import run_pipeline

INTEGRATION_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = INTEGRATION_ROOT / "config.example.yaml"
ADAPTER_ROOT = INTEGRATION_ROOT.parent / "ingest" / "rapid_replay_adapter"
# The adapter venv layout is platform-dependent (2026-12-17 CI fix: the
# Windows-only Scripts/python.exe check made the two adapter-entry tests
# skip on Linux runners even after `uv sync` created .venv/bin/python).
if sys.platform == "win32":
    ADAPTER_VENV_PY = ADAPTER_ROOT / ".venv" / "Scripts" / "python.exe"
else:
    ADAPTER_VENV_PY = ADAPTER_ROOT / ".venv" / "bin" / "python"
CUTOUT_FIXTURES = ADAPTER_ROOT / "tests" / "fixtures" / "cutouts"


@pytest.fixture(scope="session")
def base_cfg() -> IntegrationConfig:
    return load_config(CONFIG_PATH)


def _write_manifest(cutouts_dir: Path, *, bad_sha: bool = False) -> Path:
    science = cutouts_dir / "roman-rapid-replay-000001_science.fits"
    reference = cutouts_dir / "roman-rapid-replay-000001_reference.fits"
    entries = [
        {
            "triggering_detection_id": "test-detection",
            "source_product_id": "roman-rapid-replay-000001",
            "native_detection_id": "rapid-synthetic-det-000001",
            "header_version": "astra-cutout-v1",
            "cutouts": [],
        }
    ]
    for kind, path in (("CUTOUT_SCIENCE", science), ("CUTOUT_REFERENCE", reference)):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if bad_sha and kind == "CUTOUT_SCIENCE":
            sha = "0" * 64
        entries[0]["cutouts"].append(
            {
                "kind": kind,
                "uri": path.as_uri(),
                "version_id": "astra-cutout-v1",
                "sha256": sha,
                "media_type": "application/fits",
                "shape": [128, 128],
                "header": {},
            }
        )
    manifest_path = cutouts_dir / "cutout_manifest.json"
    manifest_path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    return manifest_path


@pytest.mark.skipif(
    not ADAPTER_VENV_PY.is_file(),
    reason="adapter venv absent (run `uv sync` in services/ingest/rapid_replay_adapter)",
)
def test_adapter_entry_end_to_end(base_cfg: IntegrationConfig, tmp_path: Path) -> None:
    """The chain starts at the adapter and still produces a zod-valid
    candidate record (same triage outcome path as the baseline)."""
    cfg = dataclasses.replace(base_cfg, chain_entry="adapter")
    result = run_pipeline(cfg, out_dir=tmp_path)

    assert result.empty is False
    assert result.detection_count >= 1
    assert result.candidate is not None
    assert result.zod_passed is True, result.zod_output

    # The adapter artifacts live under out/adapter_step0 (wiring-override
    # config + cutout products + manifest).
    work = tmp_path / "adapter_step0"
    assert (work / "adapter_config.yaml").is_file()
    assert (work / "cutouts" / "cutout_manifest.json").is_file()
    assert len(list((work / "cutouts").glob("*.fits"))) == 2

    # result.candidate is the assembled section 4.5 record (a dict),
    # already zod-validated (result.zod_passed above). The adapter entry
    # reproduces the baseline triage path: scenario-synthesized scores +
    # the no-match catalog fixtures materialized for this candidate id ->
    # PENDING_REVIEW.
    record = result.candidate
    assert record is not None
    assert record["schema_version"] == "astra.candidate.v1"
    assert record["status"] == "PENDING_REVIEW"


@pytest.mark.skipif(
    not ADAPTER_VENV_PY.is_file(),
    reason="adapter venv absent (run `uv sync` in services/ingest/rapid_replay_adapter)",
)
def test_adapter_entry_empty_replay_dir(base_cfg: IntegrationConfig, tmp_path: Path) -> None:
    """No valid alerts -> the documented clean/empty path (exit 0, zod
    skipped, note carries the step-0 outcome)."""
    empty_replay = tmp_path / "empty_replay"
    empty_replay.mkdir()
    cfg = dataclasses.replace(base_cfg, chain_entry="adapter", adapter_replay_dir=empty_replay)
    result = run_pipeline(cfg, out_dir=tmp_path / "out")

    assert result.empty is True
    assert result.detection_count == 0
    assert result.candidate is None
    assert result.zod_passed is None
    assert result.note is not None
    assert "no valid alerts" in result.note


def test_bridge_unit_loads_committed_cutouts(tmp_path: Path) -> None:
    """The bridge loads the committed deterministic cutouts into paired
    ExposureInputs via diffextract's OWN loader (no diffextract edit)."""
    assert CUTOUT_FIXTURES.is_dir(), "committed cutout fixtures missing - run scripts/regenerate_cutouts.py"
    cutouts_dir = tmp_path / "cutouts"
    cutouts_dir.mkdir()
    for f in sorted(CUTOUT_FIXTURES.glob("*.fits")):
        shutil.copy(f, cutouts_dir / f.name)
    manifest_path = _write_manifest(cutouts_dir)

    result = load_alert_exposures(manifest_path)
    assert len(result.alerts) == 1
    alert = result.alerts[0]
    assert alert.triggering_detection_id == "test-detection"
    assert alert.science.data.shape == (128, 128)
    assert alert.reference.data.shape == (128, 128)
    assert alert.science.mjd_tdb == 61001.002083333
    assert alert.science.filter_id == "F158"
    assert alert.science.survey == "ROMAN_SIMULATED"
    assert alert.science.wcs is not None and alert.science.wcs_error is None


def test_bridge_rejects_sha_mismatch(tmp_path: Path) -> None:
    """Integrity discipline: a tampered sha256 fails loudly (BridgeError),
    never loads unverified bytes."""
    cutouts_dir = tmp_path / "cutouts"
    cutouts_dir.mkdir()
    for f in sorted(CUTOUT_FIXTURES.glob("*.fits")):
        shutil.copy(f, cutouts_dir / f.name)
    manifest_path = _write_manifest(cutouts_dir, bad_sha=True)
    with pytest.raises(BridgeError, match="sha256 mismatch"):
        load_alert_exposures(manifest_path)


def test_config_rejects_invalid_chain_entry(tmp_path: Path) -> None:
    """E2 discipline: an invalid chain_entry lists every problem at once."""
    text = CONFIG_PATH.read_text(encoding="utf-8")
    bad = text.replace("chain_entry: diffextract_fixture", "chain_entry: bogus_entry")
    bad_path = tmp_path / "config_bad.yaml"
    bad_path.write_text(bad, encoding="utf-8")
    with pytest.raises(IntegrationConfigError, match="chain_entry"):
        load_config(bad_path)
