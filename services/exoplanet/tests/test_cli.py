"""CLI tests (R9, AC9): exit codes 0/1/2, candidate JSON on stdout, options.

    python -m exoplanet --config config.example.yaml \
        --lightcurve tests/fixtures/lightcurves/transit_injected.csv
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from exoplanet.__main__ import main

TESTS_DIR = Path(__file__).resolve().parent
PKG_DIR = TESTS_DIR.parent
CONFIG = PKG_DIR / "config.example.yaml"
FIXTURES = TESTS_DIR / "fixtures"
LC = FIXTURES / "lightcurves" / "transit_injected.csv"
REG = FIXTURES / "registry"


def test_cli_success_emits_candidate_json(capsys):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(LC)])
    out = capsys.readouterr().out
    assert rc == 0
    d = json.loads(out)
    assert d["schema_version"] == "astra.transit-candidate.v1"
    assert d["status"] == "PENDING_REVIEW"
    assert d["candidate_id"]
    assert d["vetting"]["disposition"] in {
        "PLANET_CANDIDATE", "ECLIPSING_BINARY", "BACKGROUND_EB",
        "STELLAR_VARIABILITY", "INSTRUMENTAL", "INCOMPLETE_EVIDENCE", "UNKNOWN",
    }


def test_cli_missing_lightcurve_exits_1(capsys, tmp_path):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(tmp_path / "nope.csv")])
    err = capsys.readouterr().err
    assert rc == 1
    assert "missing" in err.lower()


def test_cli_missing_config_exits_2(capsys, tmp_path):
    rc = main(["--config", str(tmp_path / "nope.yaml"), "--lightcurve", str(LC)])
    assert rc == 2


def test_cli_invalid_config_exits_2(capsys, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: astra.exoplanet.config.v999\n", encoding="utf-8")
    rc = main(["--config", str(bad), "--lightcurve", str(LC)])
    assert rc == 2


def test_cli_registry_dir_populates_registry_block(capsys):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(LC),
               "--registry-dir", str(REG)])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    r = d["registry"]
    # transit_injected matches no fixture entry -> novel candidate
    assert r["confirmed_planet_match_posterior"] == 0.0
    assert r["toi_koi_match"] is None


def test_cli_missing_registry_dir_exits_1(capsys, tmp_path):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(LC),
               "--registry-dir", str(tmp_path / "nope")])
    assert rc == 1


def test_cli_output_dir_writes_replay_manifest(capsys, tmp_path):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(LC),
               "--output-dir", str(tmp_path)])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    replay = Path(d["replay_manifest_uri"])
    assert replay.is_file()
    manifest = json.loads(replay.read_text(encoding="utf-8"))
    assert manifest["candidate_id"] == d["candidate_id"]
    assert manifest["evidence_hash"] == d["evidence_hash"]


def test_cli_target_overrides(capsys):
    rc = main(["--config", str(CONFIG), "--lightcurve", str(LC),
               "--target-id", "TIC 42", "--mission", "KEPLER", "--sector", "7"])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    assert d["target"]["target_id"] == "TIC 42"
    assert d["target"]["mission"] == "KEPLER"
    assert d["target"]["sectors"] == [7]


def test_module_entrypoint_runs(capsys):
    """`python -m exoplanet` (the documented R9 invocation) works end to end."""
    proc = subprocess.run(
        [sys.executable, "-m", "exoplanet",
         "--config", str(CONFIG), "--lightcurve", str(LC)],
        capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    d = json.loads(proc.stdout)
    assert d["schema_version"] == "astra.transit-candidate.v1"