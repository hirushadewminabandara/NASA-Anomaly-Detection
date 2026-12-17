"""Exoplanet track CLI (R9).

    python -m exoplanet --config config.example.yaml \
        --lightcurve tests/fixtures/lightcurves/transit_injected.csv

Emits the TransitCandidate JSON (§4.8 schema) to stdout. Exit codes:
``0`` success, ``1`` missing fixture (or pipeline failure), ``2`` bad config.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .adapters.fixture_lightcurves import load_lightcurve, load_registry_fixtures
from .config import ConfigError, ExoplanetConfig
from .pipeline import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="exoplanet",
        description="ASTRA exoplanet transit discovery track scaffold (parent 3.8 / 4.8)",
    )
    parser.add_argument("--config", required=True, help="path to the config YAML")
    parser.add_argument("--lightcurve", required=True, help="path to a light-curve CSV fixture")
    parser.add_argument("--target-id", default=None, help="target identifier (default: light-curve stem)")
    parser.add_argument("--mission", default=None, help="TESS | KEPLER | K2 (default: config)")
    parser.add_argument("--sector", type=int, default=None, help="sector / quarter / campaign")
    parser.add_argument("--registry-dir", default=None, help="directory with registry fixture JSON")
    parser.add_argument("--output-dir", default=None, help="write the replay manifest + periodogram here")
    args = parser.parse_args(argv)

    try:
        config = ExoplanetConfig.load(args.config)
    except (ConfigError, FileNotFoundError, OSError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    lc_path = Path(args.lightcurve)
    if not lc_path.is_file():
        print(f"missing light-curve fixture: {lc_path}", file=sys.stderr)
        return 1

    mission = args.mission or config.mission_defaults.mission
    target_id = args.target_id or lc_path.stem
    lc = load_lightcurve(
        lc_path,
        target_id=target_id,
        mission=mission,
        author=config.mission_defaults.author,
        sector=args.sector,
        cadence_seconds=config.mission_defaults.cadence_seconds,
    )

    registry_fixtures = None
    if args.registry_dir:
        registry_dir = Path(args.registry_dir)
        if not registry_dir.is_dir():
            print(f"missing registry fixture dir: {registry_dir}", file=sys.stderr)
            return 1
        registry_fixtures = load_registry_fixtures(registry_dir)

    try:
        candidate = run_pipeline(
            lc, config, registry_fixtures=registry_fixtures, output_dir=args.output_dir
        )
    except Exception as exc:  # safety net: a pipeline failure exits 1, not a trace
        print(f"pipeline error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(candidate.to_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())