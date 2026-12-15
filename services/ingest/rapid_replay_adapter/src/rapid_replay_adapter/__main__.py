"""Command-line entry point for the RAPID replay adapter."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Sequence

from rapid_replay_adapter.adapter import RapidReplayAdapter
from rapid_replay_adapter.config import AdapterConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m rapid_replay_adapter",
        description="Replay archived synthetic Roman RAPID alerts and emit parent-normalized records.",
    )
    parser.add_argument("--config", required=True, help="Path to YAML configuration")
    parser.add_argument(
        "--replay-dir",
        type=Path,
        default=None,
        help="Directory containing .json or .jsonl replay packets",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete checkpoint, quarantine, and output before replaying",
    )
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Print the JSON summary but do not print paths",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    replay_dir = args.replay_dir
    if replay_dir is not None and not replay_dir.is_dir():
        print(f"error: replay directory not found: {replay_dir}", file=sys.stderr)
        return 2

    config = AdapterConfig.from_yaml(args.config)
    adapter = RapidReplayAdapter(config)
    result = asyncio.run(adapter.run(replay_dir or config.replay_dir, reset=args.reset))
    summary = {
        "valid_records": result.valid_records,
        "quarantined_records": result.quarantined_records,
        "skipped_records": result.skipped_records,
        "reasons": result.reasons,
    }
    print(json.dumps(summary, sort_keys=True))
    if not args.summary_only:
        print(f"output: {config.output_records_path}")
        print(f"quarantine: {config.quarantine_records_path}")
        print(f"checkpoint: {config.checkpoint_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
