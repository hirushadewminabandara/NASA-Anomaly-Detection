"""Minimal valid PDF export (D5, R9) - pure-Python writer, NO dependencies.

Tool choice recorded (D5): approach A - a pure-Python minimal PDF writer.
reportlab/fpdf2 are heavy dependencies for a scaffold-grade artifact, and
§9.4's production target is server-side Playwright/Chromium rendering of the
same package view anyway. The PDF here is a **presentation, not the source
of truth** (§9.4).

Structure: ``%PDF-1.4`` header, one US-Letter page (config geometry),
Helvetica/Helvetica-Bold, an UNCOMPRESSED content stream (report narrative:
title, status, identifiers, hashes, discovery, position, machine analysis,
sign-off, registry submission, exports, follow-up), a correct byte-offset xref
table, trailer with /Root, and ``%%EOF``. Deterministic: no /CreationDate or
any other wall-clock field. No binary PDF fixture is committed - tests
generate PDFs in ``tmp_path`` (R9/AC10).
"""

from __future__ import annotations

from pathlib import Path

from .config import ReportingConfig
from .models import Report

_MAX_LINE_CHARS = 100  # scaffold truncation (documented; not a render engine)


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _clip(line: str) -> str:
    if len(line) > _MAX_LINE_CHARS:
        return line[: _MAX_LINE_CHARS - 3] + "..."
    return line


def report_pdf_lines(report: Report) -> list[str]:
    """The narrative lines rendered into the PDF (D9: report rendered)."""
    ma = report.machine_analysis
    mv = ma.model_versions.to_dict()
    so = report.sign_off
    rs = report.registry_submission
    ex = report.exports
    ident = report.identifiers
    disc = report.discovery
    pos = report.position
    ell = pos.uncertainty_ellipse_arcsec

    def fmt(value: object) -> str:
        return "null" if value is None else str(value)

    lines = [
        f"ASTRA Discovery Report - {report.report_id}",
        "",
        f"status: {report.status.value}",
        f"candidate_id: {report.candidate_id}",
        f"assertion_version: {report.assertion_version}",
        f"evidence_hash: {report.evidence_hash}",
        f"package_sha256: {fmt(report.package_sha256)}",
        "",
        "Identifiers:",
        f"  internal_designation: {fmt(ident.internal_designation)}",
        f"  registry_object_id: {fmt(ident.registry_object_id)}",
        f"  official_designation: {fmt(ident.official_designation)}",
        f"  report_correlation_id: {fmt(ident.report_correlation_id)}",
        f"  report_type: {report.report_type}",
        "",
        "Discovery:",
        f"  first_detection_mjd_tdb: {disc.first_detection_mjd_tdb}",
        f"  observatory: {fmt(disc.observatory)}",
        f"  instrument: {fmt(disc.instrument)}",
        f"  observer_program: {fmt(disc.observer_program)}",
        f"  discovery_or_rediscovery: {disc.discovery_or_rediscovery}",
        "",
        f"Position ({pos.frame}):",
        f"  ra_deg: {pos.ra_deg}",
        f"  dec_deg: {pos.dec_deg}",
        f"  uncertainty_ellipse_arcsec: major={ell.major} minor={ell.minor} "
        f"position_angle_deg={ell.position_angle_deg}",
        "",
        "Machine analysis:",
        f"  real_probability: {fmt(ma.real_probability)}",
        f"  anomaly_score: {fmt(ma.anomaly_score)}",
        f"  provisional_class: {ma.provisional_class}",
        f"  model_versions: {mv}",
        "",
        "Sign-off:",
        f"  reviewer: {fmt(so.reviewer)}",
        f"  reviewer_signed_evidence_hash: {fmt(so.reviewer_signed_evidence_hash)}",
        f"  pi_approver: {fmt(so.pi_approver)}",
        f"  pi_signed_package_sha256: {fmt(so.pi_signed_package_sha256)}",
        "",
        "Registry submission:",
        f"  state: {rs.state}",
        f"  submitted_at: {fmt(rs.submitted_at)}",
        f"  acknowledged_at: {fmt(rs.acknowledged_at)}",
        f"  receipt_uri: {fmt(rs.receipt_uri)}",
        "",
        "Exports:",
        f"  json_uri: {fmt(ex.json_uri)}",
        f"  voevent_uri: {fmt(ex.voevent_uri)}",
        f"  pdf_uri: {fmt(ex.pdf_uri)}",
        "",
        "Recommended follow-up:",
    ]
    if report.recommended_followup:
        lines.extend(f"  - {_clip(item)}" for item in report.recommended_followup)
    else:
        lines.append("  (none)")
    lines.extend(["", "Photometry rows: " + str(len(report.photometry)),
                  "Spectra rows: " + str(len(report.spectra)),
                  "Catalog crossmatch rows: " + str(len(report.catalog_crossmatches))])
    return lines


def build_pdf_bytes(report: Report, config: ReportingConfig) -> bytes:
    """Deterministic, structurally valid single-page PDF bytes (D5)."""
    width = float(config.pdf.page_width_pt)
    height = float(config.pdf.page_height_pt)
    font_size = float(config.pdf.font_size_pt)
    margin = float(config.pdf.margin_pt)
    leading = 1.4 * font_size

    lines = [_clip(line) for line in report_pdf_lines(report)]
    title = lines[0] if lines else "ASTRA Discovery Report"
    body = lines[1:]
    # Single page: truncate overflow (scaffold-grade; production renders all).
    capacity = max(int((height - 2.0 * margin - 2.0 * font_size) // leading), 1)
    body = body[:capacity]

    # Content stream: bold title, then the body in a leading-positioned block.
    y_title = height - margin - font_size
    y_body = y_title - 2.0 * font_size
    ops = [
        f"BT /F2 {1.4 * font_size:g} Tf {margin:g} {y_title:g} Td ({_escape(title)}) Tj ET",
        f"BT /F1 {font_size:g} Tf {leading:g} TL {margin:g} {y_body:g} Td",
    ]
    for line in body:
        ops.append(f"({_escape(line)}) Tj T*")
    ops.append("ET")
    stream = ("\n".join(ops)).encode("latin-1", errors="replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:g} {height:g}] "
            f"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 4 0 R >>"
        ).encode("ascii"),
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
    ]

    header = b"%PDF-1.4\n"
    out = bytearray(header)
    offsets: list[int] = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"

    xref_offset = len(out)
    size = len(objects) + 1
    xref = [f"xref\n0 {size}\n", "0000000000 65535 f \n"]
    xref.extend(f"{offset:010d} 00000 n \n" for offset in offsets)
    trailer = (
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    )
    out += ("".join(xref) + trailer).encode("ascii")
    return bytes(out)


def write_export_pdf(report: Report, config: ReportingConfig, path: str | Path) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(build_pdf_bytes(report, config))
    return target.resolve().as_uri()