"""CLI (R10): build a report from a candidate fixture and emit exports.

    python -m reporting --config config.example.yaml \
        --candidate tests/fixtures/candidates/candidate_transient.json \
        --out-dir out/

Emits the report JSON, VOEvent XML, and PDF bytes into the out dir and
prints a JSON summary. Exit codes: 0 success, 1 candidate/build/IO error,
2 bad config.

Order (D3/D9, no circularity): exports URIs are set from the deterministic
out-dir paths FIRST, then the package is finalized (the hash covers the
exports block), then all three files are written.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .adapters.fixture_candidates import load_candidate
from .build_report import BuildError, build_report, finalize_package
from .config import ConfigError, ReportingConfig
from .export_json import export_report_json
from .export_pdf import build_pdf_bytes
from .export_voevent import export_voevent_xml


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reporting",
        description="Build a §4.6 discovery report from a candidate fixture "
                    "and emit JSON / VOEvent / PDF exports.",
    )
    parser.add_argument("--config", required=True, help="path to config YAML")
    parser.add_argument("--candidate", required=True,
                        help="path to a §4.5 or §4.8 candidate fixture JSON")
    parser.add_argument("--out-dir", default=None,
                        help="output directory (default: config paths.out_dir)")
    parser.add_argument("--designation", default=None,
                        help="internal designation for sources that carry none "
                             "(e.g. §4.8 transit candidates)")
    args = parser.parse_args(argv)

    try:
        config = ReportingConfig.load(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    try:
        candidate = load_candidate(args.candidate)
    except (OSError, ValueError) as exc:
        print(f"candidate error: {exc}", file=sys.stderr)
        return 1

    try:
        report = build_report(candidate, config, internal_designation=args.designation)
    except BuildError as exc:
        print(f"build error: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir) if args.out_dir else config.paths.out_dir
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "report.json"
        voevent_path = out_dir / "voevent.xml"
        pdf_path = out_dir / "report.pdf"

        # Exports URIs first (deterministic from out dir), then finalize the
        # package hash over the document INCLUDING the exports block (D3).
        report.exports.json_uri = json_path.resolve().as_uri()
        report.exports.voevent_uri = voevent_path.resolve().as_uri()
        report.exports.pdf_uri = pdf_path.resolve().as_uri()
        package_sha256 = finalize_package(report)

        json_path.write_bytes(export_report_json(report))
        voevent_path.write_bytes(export_voevent_xml(report, config))
        pdf_path.write_bytes(build_pdf_bytes(report, config))
    except OSError as exc:
        print(f"output error: {exc}", file=sys.stderr)
        return 1

    summary = {
        "report_id": report.report_id,
        "status": report.status.value,
        "candidate_id": report.candidate_id,
        "assertion_version": report.assertion_version,
        "evidence_hash": report.evidence_hash,
        "package_sha256": package_sha256,
        "internal_designation": report.identifiers.internal_designation,
        "report_type": report.report_type,
        "exports": {
            "json_uri": report.exports.json_uri,
            "voevent_uri": report.exports.voevent_uri,
            "pdf_uri": report.exports.pdf_uri,
        },
        "out_dir": str(out_dir.resolve()),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())