"""CLI entry point (requirement R10): ``python -m crossmatch``.

Usage:
    python -m crossmatch --config config.example.yaml --candidate <path.json>
                         [--output <path.json>]

Exit codes: 0 success; 2 configuration/candidate/fixture error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _fail(message: str) -> int:
    print(f"crossmatch: error: {message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m crossmatch",
        description="ASTRA Phase 1 fixture-backed catalog cross-match.",
    )
    parser.add_argument("--config", required=True, help="path to crossmatch config YAML")
    parser.add_argument("--candidate", required=True, help="path to astra.candidate.v1 JSON record")
    parser.add_argument("--output", default=None, help="write result JSON here (default: stdout)")
    args = parser.parse_args(argv)

    from crossmatch.config import CrossmatchConfig
    from crossmatch.engine import crossmatch_candidate, load_candidate

    try:
        config = CrossmatchConfig.load(args.config)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        return _fail(f"cannot load config {args.config}: {exc}")

    try:
        candidate = load_candidate(args.candidate)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        return _fail(f"cannot load candidate {args.candidate}: {exc}")

    try:
        result = crossmatch_candidate(candidate, config)
    except FileNotFoundError as exc:
        return _fail(str(exc))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        return _fail(f"crossmatch failed: {exc}")

    payload = json.dumps(result.to_dict(), indent=2, sort_keys=False)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())