"""CLI (task R4).

    python -m integration --config config.example.yaml \
        --science <path to injected.fits> \
        --reference-stack <path to stack_5> \
        --out out/candidate_integrated.json \
        --compat-report out/compatibility_report.md

Exit codes: 0 success | 1 missing fixture/IO | 2 bad config | 3 zod
validation failure. ``--science`` / ``--reference-stack`` / ``--out`` /
``--compat-report`` override the config values; the config remains the
single source for everything else (thresholds live in each sibling
module's own config - task R6).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from integration.config import IntegrationConfigError, load_config
from integration.pipeline import IntegrationError, ZodValidationFailure, run_pipeline
from integration.validate_zod import NodeToolchainUnavailable


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m integration",
        description=(
            "ASTRA Phase 1 integration harness: run the full science chain "
            "(diffextract -> anomaly -> crossmatch -> triage) on real fixture "
            "data, assemble the section 4.5 candidate record, validate it "
            "against the REAL web BFF zod schema, and emit the boundary "
            "compatibility report."
        ),
    )
    parser.add_argument("--config", required=True, help="integration config YAML path")
    parser.add_argument(
        "--science", default=None, help="override: science FITS path (default: config fixtures.science)"
    )
    parser.add_argument(
        "--reference-stack",
        default=None,
        help="override: reference stack directory (default: config fixtures.reference_stack)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="override: candidate bundle output path (default: config outputs.candidate under outputs.dir)",
    )
    parser.add_argument(
        "--compat-report",
        default=None,
        help="override: compatibility report output path (default: config outputs.compatibility_report)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        cfg = load_config(args.config)
    except IntegrationConfigError as exc:
        print(f"config error (exit 2):\n{exc}", file=sys.stderr)
        return 2

    try:
        result = run_pipeline(
            cfg,
            science=args.science,
            reference_stack=args.reference_stack,
            out_dir=Path(args.out).parent if args.out else None,
            candidate_out=args.out,
            compat_report_out=args.compat_report,
        )
    except ZodValidationFailure as exc:
        print(f"zod validation failure (exit 3):\n{exc}", file=sys.stderr)
        return 3
    except (IntegrationError, NodeToolchainUnavailable, FileNotFoundError) as exc:
        print(f"integration error (exit 1):\n{exc}", file=sys.stderr)
        return 1

    if result.empty:
        print("detections: 0 | candidates: 0 | zod: skipped")
        print(f"note: {result.note}")
    else:
        print(f"scenario: {result.scenario}")
        print(f"detections: {result.detection_count}")
        print(f"candidate_id: {result.candidate_id}")
        print(f"feature_hash: {result.feature_hash}")
        print(f"evidence_hash: {result.evidence_hash}")
        print(f"zod validation: {'PASS' if result.zod_passed else 'FAIL'}")
        for name, path in result.out_paths.items():
            print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
