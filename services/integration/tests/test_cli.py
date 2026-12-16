"""CLI tests (task R4, R5): --help works; exit codes 0/1/2/3 map exactly;
the --out / --compat-report overrides write to the requested paths.

The exit-code mapping tests monkeypatch run_pipeline/load_config (fast,
no chain rerun); the full-run test exercises the real CLI once (AC2)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import integration.__main__ as cli
from integration.config import IntegrationConfigError
from integration.pipeline import IntegrationError, ZodValidationFailure

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "config.example.yaml"


def run_cli(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "integration", *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=timeout,
    )


def test_help_works():
    proc = run_cli(["--help"], timeout=60)
    assert proc.returncode == 0
    assert "usage" in proc.stdout.lower()
    assert "--config" in proc.stdout
    assert "--science" in proc.stdout
    assert "--reference-stack" in proc.stdout
    assert "--out" in proc.stdout
    assert "--compat-report" in proc.stdout


def test_bad_config_exit_2(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("schema_version: wrong\nscenario: nope\n", encoding="utf-8")
    proc = run_cli(["--config", str(p)], timeout=60)
    assert proc.returncode == 2
    assert "config error" in proc.stderr


def test_missing_fixture_exit_1(tmp_path):
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    raw["fixtures"]["science"] = str(tmp_path / "does_not_exist.fits")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    proc = run_cli(["--config", str(p)], timeout=120)
    assert proc.returncode == 1
    assert "missing" in proc.stderr.lower()


def test_full_run_exit_0(tmp_path):
    """AC2: the real CLI on injected.fits emits the candidate JSON and
    the compatibility report and exits 0."""
    out = tmp_path / "candidate_integrated.json"
    compat = tmp_path / "compatibility_report.md"
    proc = run_cli(
        [
            "--config", str(EXAMPLE),
            "--out", str(out),
            "--compat-report", str(compat),
        ]
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "zod validation: PASS" in proc.stdout
    assert out.is_file() and compat.is_file()
    bundle = json.loads(out.read_text(encoding="utf-8"))
    assert bundle["candidate"]["schema_version"] == "astra.candidate.v1"
    assert bundle["zod_validation"]["passed"] is True
    assert bundle["detection_count"] >= 1
    assert "AC7 invariant holds." in compat.read_text(encoding="utf-8")


def test_exit_code_mapping_config_error(monkeypatch):
    def raiser(*args, **kwargs):
        raise IntegrationConfigError("boom")

    monkeypatch.setattr(cli, "load_config", raiser)
    assert cli.main(["--config", "whatever.yaml"]) == 2


def test_exit_code_mapping_integration_error(monkeypatch):
    # load_config must succeed so main() reaches the patched run_pipeline.
    monkeypatch.setattr(cli, "load_config", lambda p: object())

    def raiser(*args, **kwargs):
        raise IntegrationError("missing fixture")

    monkeypatch.setattr(cli, "run_pipeline", raiser)
    assert cli.main(["--config", "whatever.yaml"]) == 1


def test_exit_code_mapping_zod_failure(monkeypatch):
    monkeypatch.setattr(cli, "load_config", lambda p: object())

    def raiser(*args, **kwargs):
        raise ZodValidationFailure("record invalid")

    monkeypatch.setattr(cli, "run_pipeline", raiser)
    assert cli.main(["--config", "whatever.yaml"]) == 3
