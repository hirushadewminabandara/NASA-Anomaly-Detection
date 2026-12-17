"""VOEvent 2.0 export tests (R8/AC9): stdlib parse, required elements,
namespace, deterministic bytes, params/group carry report fields."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from reporting.build_report import build_report
from reporting.export_voevent import (
    VOEVENT_NS,
    export_voevent_xml,
    ivorn_for,
    mjd_to_iso,
    write_export_voevent,
)

NS = f"{{{VOEVENT_NS}}}"


def test_parses_with_stdlib(report, config):
    root = ET.fromstring(export_voevent_xml(report, config))
    assert root.tag == f"{NS}VOEvent"


def test_required_elements_present(report, config):
    root = ET.fromstring(export_voevent_xml(report, config))
    assert root.get("ivorn")
    assert root.get("role") == config.voevent.role == "TEST"
    for name in ("Who", "What", "WhereWhen", "How", "Why", "Citations", "Params", "Group"):
        assert root.find(f"{NS}{name}") is not None, name


def test_namespace_declared(report, config):
    data = export_voevent_xml(report, config)
    assert data.startswith(b"<?xml version=")
    assert VOEVENT_NS.encode("utf-8") in data


def test_ivorn_format(report, config):
    assert ivorn_for(report, config) == f"{config.voevent.authority}/VOEvent/{report.report_id}"


def test_params_carry_report_fields(config, transient_candidate, finalized_report):
    # NOTE: finalized_report mutates the same report object the `report`
    # fixture would hand back, so build a FRESH draft for the pre-finalize
    # half of this test.
    from reporting.build_report import build_report

    draft = build_report(transient_candidate, config)
    root = ET.fromstring(export_voevent_xml(draft, config))
    params = {p.get("key"): p.text for p in root.iter(f"{NS}Param")}
    # pre-finalize: no package hash param yet
    assert "package_sha256" not in params
    assert {"candidate_id", "evidence_hash", "report_type", "ra_deg", "dec_deg"} <= set(params)
    assert params["candidate_id"] == draft.candidate_id

    root2 = ET.fromstring(export_voevent_xml(finalized_report, config))
    params2 = {p.get("key"): p.text for p in root2.iter(f"{NS}Param")}
    assert params2["package_sha256"] == finalized_report.package_sha256


def test_group_references_report_fields(report, config):
    root = ET.fromstring(export_voevent_xml(report, config))
    group = root.find(f"{NS}Group")
    assert group is not None
    gkeys = {p.get("key") for p in group.iter(f"{NS}Param")}
    assert {"report_id", "status", "report_correlation_id"} <= gkeys
    rid = {p.get("key"): p.text for p in group.iter(f"{NS}Param")}["report_id"]
    assert rid == report.report_id


def test_datetime_derived_from_mjd(report, config):
    root = ET.fromstring(export_voevent_xml(report, config))
    dt = root.find(f"{NS}Who/{NS}DateTime")
    assert dt is not None
    assert dt.text == mjd_to_iso(report.discovery.first_detection_mjd_tdb)
    # valid ISO-8601
    from datetime import datetime

    datetime.fromisoformat(dt.text)


def test_deterministic_bytes(report, config):
    assert export_voevent_xml(report, config) == export_voevent_xml(report, config)


def test_transit_report_exports(config, transit_candidate):
    r = build_report(transit_candidate, config)
    data = export_voevent_xml(r, config)
    root = ET.fromstring(data)
    assert root.get("ivorn", "").endswith(r.report_id)
    params = {p.get("key"): p.text for p in root.iter(f"{NS}Param")}
    assert params["evidence_hash"] == r.evidence_hash


def test_write_export_voevent(tmp_path, report, config):
    target = tmp_path / "voevent.xml"
    uri = write_export_voevent(report, config, target)
    assert uri.startswith("file:///") and uri.endswith("voevent.xml")
    ET.fromstring(target.read_bytes())  # parses