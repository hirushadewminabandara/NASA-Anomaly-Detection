"""End-to-end lifecycle tests: build -> sign -> approve -> submit ->
reconcile, plus edit-invalidation and determinism across full runs."""

from __future__ import annotations

import json

import pytest

from reporting.build_report import build_report, finalize_package
from reporting.export_json import export_report_json, write_export_json
from reporting.export_pdf import build_pdf_bytes, write_export_pdf
from reporting.export_voevent import export_voevent_xml, write_export_voevent
from reporting.models import ReportStatus
from reporting.signoff import (
    StaleSignOffError,
    approve,
    check_evidence_fresh,
    mark_stale,
    pi_sign,
    reapprove_failed,
    reviewer_sign,
)
from reporting.state_machine import InvalidTransitionError, reconcile_unknown, submit, transition

REV = "reviewer@example.org"
PI = "pi@example.org"
TS_R = "2026-12-17T04:00:00.000Z"
TS_P = "2026-12-17T04:05:00.000Z"
TS_S = "2026-12-17T04:10:00.000Z"
TS_A = "2026-12-17T04:10:05.000Z"


def _to_approved(report, config):
    reviewer_sign(report, REV, "evidence reviewed", report.evidence_hash, signed_at=TS_R)
    finalize_package(report)
    pi_sign(report, PI, "package approved", report.package_sha256, signed_at=TS_P)
    approve(report)
    assert report.status is ReportStatus.APPROVED
    return report


def test_full_lifecycle_transient(config, transient_candidate, tmp_path):
    # §2.6 order: reviewer confirmation -> export preview (URIs + package
    # finalize) -> PI signs the package hash -> approve -> submit.
    report = build_report(transient_candidate, config)
    reviewer_sign(report, REV, "evidence reviewed", report.evidence_hash, signed_at=TS_R)
    report.exports.json_uri = (tmp_path / "report.json").resolve().as_uri()
    report.exports.voevent_uri = (tmp_path / "voevent.xml").resolve().as_uri()
    report.exports.pdf_uri = (tmp_path / "report.pdf").resolve().as_uri()
    pkg = finalize_package(report)
    pi_sign(report, PI, "package approved", pkg, signed_at=TS_P)
    approve(report)
    assert report.status is ReportStatus.APPROVED

    submit(report, "acknowledge", submitted_at=TS_S, acknowledged_at=TS_A,
           receipt_uri="s3://registry/receipt/0001")
    assert report.status is ReportStatus.ACKNOWLEDGED
    assert report.registry_submission.state == "ACKNOWLEDGED"

    write_export_json(report, tmp_path / "report.json")
    write_export_voevent(report, config, tmp_path / "voevent.xml")
    write_export_pdf(report, config, tmp_path / "report.pdf")

    doc = json.loads((tmp_path / "report.json").read_bytes())
    assert doc["status"] == "ACKNOWLEDGED"
    assert doc["package_sha256"] == pkg
    assert doc["sign_off"]["reviewer"] == REV
    assert doc["sign_off"]["reviewer_signed_evidence_hash"] == report.evidence_hash
    assert doc["sign_off"]["pi_approver"] == PI
    assert doc["sign_off"]["pi_signed_package_sha256"] == pkg
    assert doc["exports"]["json_uri"].endswith("report.json")
    assert doc["exports"]["voevent_uri"].endswith("voevent.xml")
    assert doc["exports"]["pdf_uri"].endswith("report.pdf")
    assert doc["registry_submission"]["receipt_uri"] == "s3://registry/receipt/0001"

    vo = (tmp_path / "voevent.xml").read_bytes()
    assert pkg.encode() in vo  # package hash carried in Params
    pdf = (tmp_path / "report.pdf").read_bytes()
    assert report.report_id.encode() in pdf
    assert b"ACKNOWLEDGED" in pdf


def test_pi_signature_does_not_perturb_package_hash(config, transient_candidate):
    report = build_report(transient_candidate, config)
    reviewer_sign(report, REV, "s", report.evidence_hash)
    pkg = finalize_package(report)
    pi_sign(report, PI, "s", pkg)
    # D3: PI fields are nulled inside the hash payload -> signing changes nothing.
    assert report.package_sha256_value() == pkg
    assert report.sign_off.pi_signed_package_sha256 == pkg


def test_edit_invalidates_signoffs(config, transient_candidate):
    # §9.3.3: any edit creates a new package hash and invalidates earlier sign-off.
    report = build_report(transient_candidate, config)
    _to_approved(report, config)
    pkg1 = report.package_sha256

    report.recommended_followup.append("obtain confirmation epoch")
    pkg2 = finalize_package(report)
    assert pkg2 != pkg1
    # stale PI signature -> refuse
    with pytest.raises(StaleSignOffError, match="PI sign-off missing or stale"):
        approve(report)
    # edit reset: APPROVED -> DRAFT is legal (D7)
    transition(report, ReportStatus.DRAFT)
    # full re-review chain on the corrected package
    reviewer_sign(report, REV, "re-reviewed", report.evidence_hash)
    pi_sign(report, PI, "re-approved", pkg2)
    approve(report)
    assert report.status is ReportStatus.APPROVED
    assert report.sign_off.pi_signed_package_sha256 == pkg2


def test_stale_evidence_needs_rereview(config, transient_candidate):
    report = build_report(transient_candidate, config)
    reviewer_sign(report, REV, "s", report.evidence_hash)
    finalize_package(report)
    # candidate re-enriched: evidence hash changed after signing (§3.7 rule 6)
    report.evidence_hash = "f" * 64
    assert not check_evidence_fresh(report, report.evidence_hash)
    mark_stale(report)
    assert report.status is ReportStatus.NEEDS_REREVIEW
    # re-review: re-sign the CURRENT evidence from NEEDS_REREVIEW
    reviewer_sign(report, REV, "current evidence accepted", report.evidence_hash)
    assert report.status is ReportStatus.REVIEWER_SIGNED
    assert report.sign_off.reviewer_signed_evidence_hash == "f" * 64


def test_failed_then_reapproved_retry(config, transient_candidate):
    report = build_report(transient_candidate, config)
    _to_approved(report, config)
    submit(report, "fail")
    assert report.status is ReportStatus.FAILED
    reapprove_failed(report)
    assert report.status is ReportStatus.APPROVED
    submit(report, "acknowledge", submitted_at=TS_S,
           receipt_uri="s3://registry/receipt/0002")
    assert report.status is ReportStatus.ACKNOWLEDGED


def test_unknown_reconciled_to_acknowledged(config, transient_candidate):
    report = build_report(transient_candidate, config)
    _to_approved(report, config)
    submit(report, "ambiguous")
    assert report.status is ReportStatus.UNKNOWN
    # blind duplicate refused while UNKNOWN
    report.status = ReportStatus.APPROVED
    with pytest.raises(InvalidTransitionError, match="never blind duplicate"):
        submit(report, "acknowledge")
    # reconciliation finds the receipt -> ACKNOWLEDGED (§2.6/§9.4)
    report.status = ReportStatus.UNKNOWN
    reconcile_unknown(report, receipt_found=True,
                      receipt_uri="s3://registry/receipt/0003",
                      acknowledged_at=TS_A)
    assert report.status is ReportStatus.ACKNOWLEDGED


def test_transit_lifecycle_with_designation(config, transit_candidate):
    report = build_report(transit_candidate, config,
                          internal_designation="ASTRA-2026-000005")
    _to_approved(report, config)
    submit(report, "acknowledge", submitted_at=TS_S,
           receipt_uri="s3://registry/receipt/0004")
    assert report.status is ReportStatus.ACKNOWLEDGED
    doc = report.to_dict()
    assert doc["identifiers"]["internal_designation"] == "ASTRA-2026-000005"
    assert doc["identifiers"]["report_correlation_id"] == "astra-2026-000005-v1"
    assert doc["discovery"]["observatory"] == "TESS"
    assert doc["machine_analysis"]["provisional_class"] == "PLANET_CANDIDATE"


def test_determinism_across_full_runs(config, transient_candidate):
    r1 = build_report(transient_candidate, config)
    r2 = build_report(transient_candidate, config)
    assert canonical_equal(r1, r2)
    assert export_report_json(r1) == export_report_json(r2)
    # exports also deterministic given identical content (no wall clock)
    assert _voevent(r1) == _voevent(r2)
    assert _pdf(r1) == _pdf(r2)


def canonical_equal(a, b):
    from reporting.canonical import canonical_json

    return canonical_json(a.to_dict()) == canonical_json(b.to_dict())


def _voevent(report):
    from reporting.config import ReportingConfig

    # deterministic bytes need a config; rebuild one from the example file
    from pathlib import Path

    cfg = ReportingConfig.load(Path(__file__).resolve().parent.parent / "config.example.yaml")
    return export_voevent_xml(report, cfg)


def _pdf(report):
    from pathlib import Path

    from reporting.config import ReportingConfig

    cfg = ReportingConfig.load(Path(__file__).resolve().parent.parent / "config.example.yaml")
    return build_pdf_bytes(report, cfg)