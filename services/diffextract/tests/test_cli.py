"""CLI contract: JSON on stdout, exit codes 0/1/2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from diffextract.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config.example.yaml"
CASES = ROOT / "tests" / "fixtures" / "exposures" / "cases"
STACK = ROOT / "tests" / "fixtures" / "exposures" / "stack_5"


def _args(science: str, *extra: str) -> list[str]:
    return ["--config", str(CONFIG), "--science", science, *extra]


def test_help(capsys):
    with pytest.raises(SystemExit) as ei:
        main(["--help"])
    assert ei.value.code == 0
    out = capsys.readouterr().out
    assert "--config" in out and "--science" in out and "--reference-stack" in out


def test_clean_json_exit0(capsys):
    rc = main(_args(str(CASES / "clean.fits"), "--reference-stack", str(STACK)))
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["region_rejected"] is False
    assert payload["detections"] == []
    assert len(payload["config_hash"]) == 64
    assert "run_id" in payload
    assert "alignment" in payload and "quality_summary" in payload
    assert payload["difference"]["sign"] == "science_minus_reference"


def test_injected_one_detection_with_extension(capsys):
    rc = main(_args(str(CASES / "injected.fits"), "--reference-stack", str(STACK)))
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["detections"]) == 1
    det = payload["detections"][0]
    assert det["extension"]["source_id"] == "diffextract-scaffold"
    assert det["photometry"]["measurement_status"] == "MEASURED"


def test_bad_config_exit2(capsys, tmp_path):
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    raw["detection"]["snr_threshold"] = -1.0
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    rc = main(["--config", str(bad), "--science", str(CASES / "clean.fits"),
               "--reference-stack", str(STACK)])
    assert rc == 2
    assert "config error" in capsys.readouterr().err


def test_missing_fixture_exit1(capsys):
    rc = main(_args(str(CASES / "no_such_file.fits"), "--reference-stack", str(STACK)))
    assert rc == 1
    assert "fixture error" in capsys.readouterr().err


def test_missing_stack_dir_exit1(capsys):
    rc = main(_args(str(CASES / "clean.fits"), "--reference-stack", str(STACK / "nope")))
    assert rc == 1
    assert "fixture error" in capsys.readouterr().err


def test_bad_wcs_rejected_json_exit0(capsys):
    # Region rejection is a documented outcome: valid JSON, exit 0.
    rc = main(_args(str(CASES / "bad_wcs.fits"), "--reference-stack", str(STACK)))
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["region_rejected"] is True
    assert payload["detections"] == []
    assert payload["rejection_reason"]


def test_missing_reference_arg_exit2():
    with pytest.raises(SystemExit) as ei:
        main(_args(str(CASES / "clean.fits")))  # no --reference / --reference-stack
    assert ei.value.code == 2


def test_pretty_flag(capsys):
    rc = main(_args(str(CASES / "clean.fits"), "--reference-stack", str(STACK), "--pretty"))
    assert rc == 0
    out = capsys.readouterr().out
    assert out.strip().startswith("{")
    assert "\n" in out  # multi-line pretty output
