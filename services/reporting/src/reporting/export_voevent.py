"""VOEvent 2.0 export (§9.4, D4) - stdlib xml.etree.ElementTree, no lxml.

Minimal valid VOEvent 2.0: root ``voe:VOEvent`` (namespace
``http://www.ivoa.net/xml/VOEvent/v2.0``) with ``ivorn`` =
``<configured IVOA authority>/VOEvent/<report_id>`` and ``role="TEST"``
(§9.4: registered/configured authority, role=test until production approval;
the fixture authority is a configured placeholder - registration deferred,
TODO.md). Groups Who / What / WhereWhen / How / Why / Citations / Params /
Group are all present (R8).

Determinism (D9): the ``Who/DateTime`` is derived from
``discovery.first_detection_mjd_tdb`` (MJD epoch 1858-11-17T00:00:00 UTC),
never wall-clock, so the same report always yields the same bytes.

Transit case (D9/TODO.md): the same minimal VOEvent is emitted for transit
reports - §4.6/§9.4 define no transit-specific ParameterGroup vocabulary, so
none is invented. Validation is a minimal structural check (required elements
+ namespace + parse round-trip); full XSD validation is deferred (no schema
dependency in this tract).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import ReportingConfig
from .models import Report

VOEVENT_NS = "http://www.ivoa.net/xml/VOEvent/v2.0"
_VOE = f"{{{VOEVENT_NS}}}"
_MJD_EPOCH = datetime(1858, 11, 17, tzinfo=timezone.utc)  # MJD 0

ET.register_namespace("voe", VOEVENT_NS)


def ivorn_for(report: Report, config: ReportingConfig) -> str:
    """ivorn = configured IVOA authority + /VOEvent/ + report_id (§9.4)."""
    return f"{config.voevent.authority}/VOEvent/{report.report_id}"


def mjd_to_iso(mjd_tdb: float) -> str:
    """MJD TDB -> ISO-8601 UTC (deterministic; no wall clock)."""
    return (_MJD_EPOCH + timedelta(days=float(mjd_tdb))).isoformat()


def build_voevent(report: Report, config: ReportingConfig) -> ET.Element:
    root = ET.Element(f"{_VOE}VOEvent")
    root.set("ivorn", ivorn_for(report, config))
    root.set("role", config.voevent.role)

    who = ET.SubElement(root, f"{_VOE}Who")
    ET.SubElement(who, f"{_VOE}DateTime").text = mjd_to_iso(
        report.discovery.first_detection_mjd_tdb
    )

    # Minimal-but-present groups (all children optional in the 2.0 schema).
    for name in ("What", "WhereWhen", "How", "Why", "Citations"):
        ET.SubElement(root, f"{_VOE}{name}")

    params = ET.SubElement(root, f"{_VOE}Params")
    param_items = [
        ("candidate_id", report.candidate_id),
        ("evidence_hash", report.evidence_hash),
        ("report_type", report.report_type),
        ("ra_deg", repr(report.position.ra_deg)),
        ("dec_deg", repr(report.position.dec_deg)),
    ]
    if report.package_sha256 is not None:
        param_items.append(("package_sha256", report.package_sha256))
    if report.identifiers.internal_designation is not None:
        param_items.append(("internal_designation", report.identifiers.internal_designation))
    for key, value in param_items:
        param = ET.SubElement(params, f"{_VOE}Param")
        param.set("key", key)
        param.text = value

    # Group: references to the report identity fields (§9.4 group semantics).
    group = ET.SubElement(root, f"{_VOE}Group")
    for key, value in (
        ("report_id", report.report_id),
        ("status", report.status.value),
        ("report_correlation_id", report.identifiers.report_correlation_id or ""),
    ):
        param = ET.SubElement(group, f"{_VOE}Param")
        param.set("key", key)
        param.text = value

    return root


def export_voevent_xml(report: Report, config: ReportingConfig) -> bytes:
    """Deterministic VOEvent 2.0 XML bytes (UTF-8 declaration)."""
    return ET.tostring(
        build_voevent(report, config), xml_declaration=True, encoding="UTF-8"
    )


def write_export_voevent(report: Report, config: ReportingConfig, path: str | Path) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(export_voevent_xml(report, config))
    return target.resolve().as_uri()