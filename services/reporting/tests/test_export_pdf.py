"""PDF export tests (R9/AC10): magic bytes, valid xref/trailer structure,
deterministic bytes, no committed binary fixtures."""

from __future__ import annotations

from pathlib import Path

from reporting.export_pdf import build_pdf_bytes, write_export_pdf

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _parse_xref(data: bytes) -> list[int]:
    """Locate startxref -> xref table; return the object offsets."""
    i = data.rfind(b"startxref")
    assert i != -1
    tail = data[i + len(b"startxref"):].strip()
    xref_off = int(tail.split(b"%%EOF")[0].strip())
    assert data[xref_off:xref_off + 4] == b"xref"
    section = data[xref_off:].split(b"trailer")[0].decode("ascii")
    lines = [ln for ln in section.split("\n") if ln.strip()]
    assert lines[0] == "xref"
    start, count = (int(x) for x in lines[1].split())
    assert start == 0
    offsets = []
    for n, entry in enumerate(lines[2:2 + count]):
        off = int(entry[:10])
        typ = entry[17]
        if n == 0:
            assert typ == "f"  # free head
            continue
        assert typ == "n"
        offsets.append(off)
    return offsets


def test_magic_and_eof(report, config):
    data = build_pdf_bytes(report, config)
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")


def test_xref_offsets_point_at_objects(report, config):
    data = build_pdf_bytes(report, config)
    offsets = _parse_xref(data)
    assert len(offsets) == 6  # objects 1..6
    for n, off in enumerate(offsets, start=1):
        assert data[off:off + len(f"{n} 0 obj")] == f"{n} 0 obj".encode("ascii")


def test_trailer_and_root(report, config):
    data = build_pdf_bytes(report, config)
    assert b"/Root 1 0 R" in data
    assert b"/Size 7" in data


def test_page_geometry(report, config):
    data = build_pdf_bytes(report, config)
    assert b"/MediaBox [0 0 612 792]" in data
    assert b"/Type /Page" in data
    assert b"/Type /Catalog" in data


def test_contains_report_text(report, config):
    data = build_pdf_bytes(report, config)
    assert report.report_id.encode("ascii") in data
    assert report.evidence_hash[:16].encode("ascii") in data
    assert b"UNKNOWN" in data  # provisional_class rendered
    assert b"ASTRA Discovery Report" in data


def test_no_creation_date(report, config):
    # determinism guarantee: no wall-clock field anywhere
    assert b"/CreationDate" not in build_pdf_bytes(report, config)


def test_deterministic(report, config):
    assert build_pdf_bytes(report, config) == build_pdf_bytes(report, config)


def test_no_committed_pdf_fixtures():
    # R9/AC10: PDFs are generated at test time in tmp_path, never committed.
    assert list(FIXTURES.rglob("*.pdf")) == []


def test_write_export_pdf(tmp_path, report, config):
    target = tmp_path / "nested" / "report.pdf"
    uri = write_export_pdf(report, config, target)
    assert uri.startswith("file:///") and uri.endswith("report.pdf")
    assert target.read_bytes().startswith(b"%PDF-1.4")


def test_signed_report_pdf_renders_signoff(finalized_report, config):
    from reporting.signoff import approve, pi_sign, reviewer_sign
    from reporting.models import ReportStatus

    reviewer_sign(finalized_report, "rev@example.org", "s",
                  finalized_report.evidence_hash)
    pi_sign(finalized_report, "pi@example.org", "s",
            finalized_report.package_sha256)
    approve(finalized_report)
    assert finalized_report.status is ReportStatus.APPROVED
    data = build_pdf_bytes(finalized_report, config)
    assert b"rev@example.org" in data
    assert b"pi@example.org" in data
    assert b"APPROVED" in data