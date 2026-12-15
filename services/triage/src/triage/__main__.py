"""CLI (acceptance criteria AC2/AC3).

    python -m triage --config config.example.yaml \
        --candidate tests/fixtures/candidates/candidate_p0_anomaly.json \
        --crossmatch tests/fixtures/crossmatch/candidate_p0_anomaly.json

Prints the JSON decision record (including the hashed audit event) on
stdout. Configuration, record and gate errors exit 2 with a stderr message
(no silent threshold default after config failure). ``--now`` fixes the
timestamp for deterministic replays.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from triage.config import ConfigValidationError
from triage.engine import decide_from_paths
from triage.gate import GateError
from triage.models import RecordLoadError
from triage.stale import parse_timestamp


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="triage",
        description=(
            "ASTRA Phase 1 triage policy: candidate + cross-match result -> "
            "decision record JSON (next state, priority, queue tier, "
            "exploration flag, hashed audit event)."
        ),
    )
    parser.add_argument(
        "--config", required=True,
        help="policy YAML config (see config.example.yaml)",
    )
    parser.add_argument(
        "--candidate", required=True,
        help="candidate record JSON (parent 4.5 subset consumed by triage)",
    )
    parser.add_argument(
        "--crossmatch", required=True,
        help="cross-match result JSON (consumed as-is, no transformation)",
    )
    parser.add_argument(
        "--now", default=None,
        help="ISO-8601 timestamp override for deterministic runs "
             "(fixes the audit timestamp and the stale-age clock)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    now = None
    if args.now is not None:
        try:
            now = parse_timestamp(args.now)
        except ValueError:
            print(
                f"error: --now is not a valid ISO-8601 timestamp: {args.now!r}",
                file=sys.stderr,
            )
            return 2

    try:
        decision = decide_from_paths(
            args.config, args.candidate, args.crossmatch, now=now
        )
    except (ConfigValidationError, RecordLoadError, GateError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    record: dict[str, Any] = decision.to_dict()
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())