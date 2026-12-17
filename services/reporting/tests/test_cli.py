"""CLI tests (R10/AC11): exit codes 0/1/2, exports written, JSON summary."""

from __future__ import annotations

import json
from pathlib import Path

from reporting.__main__ import main

SERVICE_ROOT = Path(__file__).resolve().parent.parent
CONFIG = SERVICE_ROOT / "config.example.yaml"
TRANSIENT = SERVICE_ROOT / "tests" / "fixtures" / "candidates" / "candidate_transient.json"
TRANSIT = SERVICE_ROOT / "tests" / "fixtures" / "candidates" / "candidate_transit.json"
ANCHOR_REPORT_ID = "1e612cb5-7406-58ad-957c-9887cbf1320a"


def test_cli_success_transient(tmp_path, capsys):
    out = tmp_path / "out"
    rc = main(["--config", str(CONFIG), "--candidate", str(TRANSIENT),
               "--out-dir", str(out)])
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "DRAFT"
    assert summary["report_id"] == ANCHOR_REPORT_ID
    assert summary["candidate_id"] == "019b20b2-7356-7f4c-9bd3-35c1d10c812f"
    assert len(summary["package_sha256"]) == 64
    assert summary["internal_designation"] == "ASTRA-2026-000001"

    assert (out / "report.json").is_file()
    assert (out / "voevent.xml").is_file()
    assert (out / "report.pdf").is_file()

    doc = json.loads((out / "report.json").read_bytes())
    assert doc["package_sha256"] == summary["package_sha256"]
    assert doc["exports"]["json_uri"].endswith("report.json")
    assert doc["exports"]["voevent_uri"].endswith("voevent.xml")
    assert doc["exports"]["pdf_uri"].endswith("report.pdf")
    assert (out / "report.pdf").read_bytes().startswith(b"%PDF-1.4")
    assert doc["status"] == "DRAFT"


def test_cli_missing_candidate_rc1(tmp_path, capsys):
    rc = main(["--config", str(CONFIG),
               "--candidate", str(tmp_path / "nope.json"),
               "--out-dir", str(tmp_path / "out")])
    assert rc == 1
    assert "candidate error" in capsys.readouterr().err


def test_cli_bad_config_rc2(tmp_path, capsys):
    rc = main(["--config", str(tmp_path / "nope.yaml"),
               "--candidate", str(TRANSIENT),
               "--out-dir", str(tmp_path / "out")])
    assert rc == 2
    assert "config error" in capsys.readouterr().err


def test_cli_bad_schema_rc1(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "astra.other.v1"}), encoding="utf-8")
    rc = main(["--config", str(CONFIG), "--candidate", str(bad),
               "--out-dir", str(tmp_path / "out")])
    assert rc == 1
    assert "build error" in capsys.readouterr().err


def test_cli_transit_with_designation(tmp_path, capsys):
    out = tmp_path / "out"
    rc = main(["--config", str(CONFIG), "--candidate", str(TRANSIT),
               "--designation", "ASTRA-2026-000005", "--out-dir", str(out)])
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["internal_designation"] == "ASTRA-2026-000005"
    assert summary["status"] == "DRAFT"
    doc = json.loads((out / "report.json").read_bytes())
    assert doc["identifiers"]["report_correlation_id"] == "astra-2026-000005-v1"
    assert doc["discovery"]["observatory"] == "TESS"