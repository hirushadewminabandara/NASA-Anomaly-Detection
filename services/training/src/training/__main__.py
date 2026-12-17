"""CLI: ``python -m training --config config.yaml``.

Loads a YAML config, runs the configured training, and writes metrics +
checkpoints under the configured output dir. torch is optional: if absent, the
command exits with an explicit, actionable message (never a silent failure).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from . import train


def _load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"config not found: {path}")
    with p.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="training", description="ASTRA training scaffold")
    parser.add_argument("--config", required=True, help="path to config.yaml")
    parser.add_argument("--out", default=None, help="override output dir (default: from config)")
    args = parser.parse_args(argv)

    config = _load_config(args.config)
    out_dir = args.out or config.get("export", {}).get("artifact_dir", "out")

    try:
        import torch  # noqa: F401
    except ImportError:
        print(
            "ERROR: torch is not installed. Training requires the optional "
            "'train' extra. Install with: uv sync --extra dev --extra train "
            "(torch is deliberately not a default dependency).",
            file=sys.stderr,
        )
        return 2

    results = train.run_training(config, out_dir=out_dir)
    print(f"training complete (device={results.get('real_bogus', results.get('anomaly_autoencoder', {})).get('device', '?')})")
    print(f"metrics: {results.get('metrics_path')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())