"""JSON export tests (R7/AC8): canonical bytes, round-trip identity, strictness."""

from __future__ import annotations

import json

import pytest

from reporting.canonical import canonical_json
from reporting.export_json import export_report_json, report_from_json, write_export_json
from reporting.models import Report


def test_export_is_canonical(report):
    data = export_report_json(report)
    assert data == canonical_json(report.to_dict()).encode("utf-8")
    assert json.loads(data) == report.to_dict()
    # compact: no insignificant whitespace
    assert b", " not in data and b": " not in data


def test_round_trip_identity(report):
    data = export_report_json(report)
    back = report_from_json(data)
    assert back.to_dict() == report.to_dict()
    assert canonical_json(back.to_dict()) == canonical_json(report.to_dict())


def test_round_trip_after_finalize(finalized_report):
    # derived floats (eigen ellipse) are canonical-precision -> stable round-trip
    data = export_report_json(finalized_report)
    back = report_from_json(data)
    assert back.to_dict() == finalized_report.to_dict()


def test_write_export_json(tmp_path, report):
    target = tmp_path / "nested" / "report.json"
    uri = write_export_json(report, target)
    assert uri.startswith("file:///")
    assert uri.endswith("report.json")
    assert target.read_bytes() == export_report_json(report)


def test_report_from_json_rejects_invented(report):
    d = report.to_dict()
    d["invented_field"] = True
    with pytest.raises(ValueError, match="unknown keys"):
        report_from_json(json.dumps(d).encode("utf-8"))


def test_report_from_json_rejects_missing(report):
    d = report.to_dict()
    del d["evidence_hash"]
    with pytest.raises(ValueError, match="missing keys"):
        report_from_json(json.dumps(d).encode("utf-8"))