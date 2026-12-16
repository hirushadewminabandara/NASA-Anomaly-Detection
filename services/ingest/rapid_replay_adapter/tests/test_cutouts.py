"""Phase 2 FITS bridge (Option A): adapter cutout production tests.

Covers (task Step 2.2):
- a valid alert produces the expected FITS products (files exist, manifest
  checksums match the file bytes, required header keys present, and no
  DIFFERENCE product per resolved default Q4);
- diffextract's ``load_exposure`` reads an adapter-produced FITS UNMODIFIED
  (subprocess against the diffextract venv - no new dependency edge into
  the adapter; the subprocess env is stripped of the kernel's PYTHONPATH
  leak, a recorded pitfall);
- determinism: same replay input -> byte-identical FITS;
- quarantined alerts emit no cutouts (the clean/empty path);
- resume does not duplicate manifest entries (merge-safe).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from astropy.io import fits

from rapid_replay_adapter.adapter import RapidReplayAdapter
from rapid_replay_adapter.config import AdapterConfig
from rapid_replay_adapter.cutouts import (
    CUTOUT_HEADER_VERSION,
    generate_cutouts_for_alert,
    load_cutout_manifest,
)
from rapid_replay_adapter.models import SyntheticAlert

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = PACKAGE_ROOT / "tests" / "fixtures"
SCHEMA_PATH = (
    PACKAGE_ROOT / "src" / "rapid_replay_adapter" / "schemas" / "astra.alert.normalized.v1.avsc"
)
PINNED_SHA256 = "bd2cde46e23bbbd6f065cab3c2c7e6db479a966c47db5f9c94790ec9480674d2"
DIFFEXTRACT_PYTHON = (
    PACKAGE_ROOT.parents[1] / "diffextract" / ".venv" / "Scripts" / "python.exe"
)


def write_config(tmp_path: Path, *, replay_dir: Path = FIXTURES) -> Path:
    """Write a complete replay-mode YAML config (no cutout keys: the
    Option A defaults apply - cutout_dir under output_dir, shape 128)."""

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


def valid_alert() -> SyntheticAlert:
    return SyntheticAlert.model_validate(
        json.loads((FIXTURES / "valid_alert.json").read_text(encoding="utf-8"))
    )


def clean_subprocess_env() -> dict[str, str]:
    """Strip the kernel's PYTHONPATH/VIRTUAL_ENV leak (recorded pitfall:
    a cp314 numpy wheel in the inherited path breaks a 3.13 venv)."""
    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "CONDA"))
    }


@pytest.fixture()
def config(tmp_path: Path) -> AdapterConfig:
    return AdapterConfig.from_yaml(write_config(tmp_path))


async def test_valid_alert_produces_cutout_products(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    result = await adapter.run(config.replay_dir, reset=True)
    assert result.valid_records == 1

    cutout_dir = config.resolved_cutout_dir
    manifest_path = cutout_dir / "cutout_manifest.json"
    assert manifest_path.is_file()
    assert sorted(p.name for p in cutout_dir.glob("*.fits")) == [
        "roman-rapid-replay-000001_reference.fits",
        "roman-rapid-replay-000001_science.fits",
    ]

    entries = load_cutout_manifest(manifest_path)
    assert len(entries) == 1
    entry = entries[0]
    kinds = {cut["kind"] for cut in entry["cutouts"]}
    assert kinds == {"CUTOUT_SCIENCE", "CUTOUT_REFERENCE"}  # Q4: no DIFFERENCE
    assert entry["source_product_id"] == "roman-rapid-replay-000001"
    assert entry["native_detection_id"] == "rapid-synthetic-det-000001"
    assert entry["header_version"] == CUTOUT_HEADER_VERSION

    # The manifest links to the normalized record by triggering_detection_id.
    record = load_jsonl(config.output_records_path)[0]
    assert entry["triggering_detection_id"] == record["triggering_detection_id"]

    for cut in entry["cutouts"]:
        suffix = "science" if cut["kind"] == "CUTOUT_SCIENCE" else "reference"
        path = cutout_dir / f"roman-rapid-replay-000001_{suffix}.fits"
        assert path.is_file()
        raw = path.read_bytes()
        assert cut["sha256"] == hashlib.sha256(raw).hexdigest()
        assert cut["media_type"] == "application/fits"
        assert cut["shape"] == [128, 128]
        assert cut["uri"].startswith("file:///")
        with fits.open(path) as hdul:
            hdr = hdul[0].header
        assert hdr["HDRVER"] == CUTOUT_HEADER_VERSION
        assert float(hdr["NOISEADU"]) == 10.0
        assert float(hdr["MJD-TDB"]) == 61001.002083333
        assert float(hdr["EXPTIME"]) == pytest.approx(360.0, abs=0.01)
        assert hdr["FILTER"] == "F158"
        assert hdr["SURVEY"] == "ROMAN_SIMULATED"
        assert hdr["BANDPASS"] == "roman-sim-1"
        assert float(hdr["SATURATE"]) == 60000.0
        assert float(hdr["PSFSIGMA"]) == 2.0
        assert str(hdr["CTYPE1"]).strip().upper() == "RA---TAN"
        assert str(hdr["CTYPE2"]).strip().upper() == "DEC--TAN"
        assert hdr["SPID"] == "roman-rapid-replay-000001"
        assert hdr["NID"] == "rapid-synthetic-det-000001"


@pytest.mark.skipif(
    not DIFFEXTRACT_PYTHON.is_file(),
    reason="diffextract venv absent (run `uv sync` in services/diffextract first)",
)
async def test_diffextract_loader_reads_adapter_cutouts_unmodified(
    config: AdapterConfig,
) -> None:
    adapter = RapidReplayAdapter(config)
    await adapter.run(config.replay_dir, reset=True)
    cutout_dir = config.resolved_cutout_dir
    science = cutout_dir / "roman-rapid-replay-000001_science.fits"
    script = (
        "import json\n"
        "import numpy as np\n"
        "from diffextract.adapters.fixture_images import load_exposure\n"
        f"e = load_exposure({science.as_posix()!r})\n"
        "print(json.dumps({\n"
        "    'data_shape': list(e.data.shape),\n"
        "    'mjd_tdb': e.mjd_tdb,\n"
        "    'exptime': e.exptime,\n"
        "    'filter_id': e.filter_id,\n"
        "    'bandpass_version': e.bandpass_version,\n"
        "    'survey': e.survey,\n"
        "    'saturation_level_adu': e.saturation_level_adu,\n"
        "    'psf_sigma_pix': e.psf_sigma_pix,\n"
        "    'variance_uniform_100': bool(np.allclose(e.variance, 100.0)),\n"
        "    'wcs_ok': e.wcs is not None,\n"
        "    'wcs_error': e.wcs_error,\n"
        "}))\n"
    )
    proc = subprocess.run(
        [str(DIFFEXTRACT_PYTHON), "-c", script],
        capture_output=True,
        text=True,
        timeout=180,
        env=clean_subprocess_env(),
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    out = json.loads(proc.stdout)
    # diffextract read the adapter product UNMODIFIED (no diffextract edit):
    assert out["data_shape"] == [128, 128]
    assert out["mjd_tdb"] == 61001.002083333
    assert out["exptime"] == pytest.approx(360.0, abs=0.01)
    assert out["filter_id"] == "F158"
    assert out["bandpass_version"] == "roman-sim-1"
    assert out["survey"] == "ROMAN_SIMULATED"
    assert out["saturation_level_adu"] == 60000.0
    assert out["psf_sigma_pix"] == 2.0
    assert out["variance_uniform_100"] is True  # variance = NOISEADU^2
    assert out["wcs_ok"] is True and out["wcs_error"] is None


def test_cutouts_are_deterministic(tmp_path: Path) -> None:
    alert = valid_alert()
    first = generate_cutouts_for_alert(alert, tmp_path / "a")
    second = generate_cutouts_for_alert(alert, tmp_path / "b")
    assert [p.kind for p in first] == [p.kind for p in second]
    for pa, pb in zip(first, second):
        assert pa.path.read_bytes() == pb.path.read_bytes()
        assert pa.sha256 == pb.sha256
        assert pa.path.name == pb.path.name


async def test_quarantined_alerts_emit_no_cutouts(tmp_path: Path) -> None:
    replay = tmp_path / "replay"
    replay.mkdir()
    shutil.copy(FIXTURES / "malformed_json.json", replay / "malformed_json.json")
    cfg = AdapterConfig.from_yaml(write_config(tmp_path, replay_dir=replay))
    adapter = RapidReplayAdapter(cfg)
    result = await adapter.run(cfg.replay_dir, reset=True)
    assert result.valid_records == 0
    assert result.quarantined_records == 1
    # The clean/empty path: no manifest, no FITS.
    assert not (cfg.resolved_cutout_dir / "cutout_manifest.json").exists()
    assert not list(cfg.resolved_cutout_dir.glob("*.fits"))


async def test_resume_does_not_duplicate_manifest_entries(config: AdapterConfig) -> None:
    adapter = RapidReplayAdapter(config)
    first = await adapter.run(config.replay_dir, reset=True)
    assert first.valid_records == 1
    manifest_path = config.resolved_cutout_dir / "cutout_manifest.json"
    assert len(load_cutout_manifest(manifest_path)) == 1

    second = await adapter.run(config.replay_dir, resume=True)
    assert second.skipped_records == 5  # every fixture file already processed
    entries = load_cutout_manifest(manifest_path)
    assert len(entries) == 1  # merge, not append
    assert len(list(config.resolved_cutout_dir.glob("*.fits"))) == 2
