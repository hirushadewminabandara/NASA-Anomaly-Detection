"""CLI: python -m diffextract --config <yaml> --science <fits>
                [--reference <fits> | --reference-stack <dir>] [--pretty]

Emits the ExtractionResult as JSON on stdout (detections + summary +
alignment + quality; no pixel arrays - R11).

Exit codes:
  0  success (including a region rejection - a documented outcome with
     valid JSON on stdout, region_rejected=true)
  1  missing/malformed fixture or IO error
  2  invalid configuration or invalid invocation (no silent defaults)
"""

from __future__ import annotations

import argparse
import json
import sys

from diffextract.adapters import FixtureInvalidError, FixtureNotFound
from diffextract.adapters.fixture_images import load_exposure, load_reference_stack
from diffextract.config import ConfigValidationError, DiffExtractConfig
from diffextract.engine import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="diffextract",
        description="ASTRA image differencing + source extraction (Phase 2 scaffold)",
    )
    parser.add_argument("--config", required=True, help="path to YAML config (see config.example.yaml)")
    parser.add_argument("--science", required=True, help="path to the science FITS")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--reference", help="path to a single reference FITS (stacked as one exposure)")
    grp.add_argument("--reference-stack", help="directory of reference FITS files to stack")
    parser.add_argument("--pretty", action="store_true", help="pretty-print the JSON output")
    args = parser.parse_args(argv)

    try:
        config = DiffExtractConfig.from_yaml(args.config)
    except ConfigValidationError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    try:
        science = load_exposure(args.science)
        if args.reference:
            stack = [load_exposure(args.reference)]
        else:
            stack = load_reference_stack(args.reference_stack)
        result = run(science, config, stack=stack)
    except (FixtureNotFound, FixtureInvalidError) as exc:
        print(f"fixture error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"IO error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        # Engine input errors (empty stack, shape mismatch, no WCS...)
        print(f"engine error: {exc}", file=sys.stderr)
        return 1

    json.dump(result.to_dict(), sys.stdout, indent=2 if args.pretty else None)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
