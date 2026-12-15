"""CLI: ``python -m anomaly --config CONFIG --detection DETECTION [--pretty]``

Exit codes (documented; no silent defaults after config failure):
- 0: scored (including a legitimate abstained result, which is valid
  output, not a CLI failure).
- 2: invalid configuration (stderr message; task R14 / AC6).
- 1: detection fixture load error or a fixture deployment error
  (missing/invalid model, calibration or embedding fixtures).
"""

from __future__ import annotations

import argparse
import json
import sys

from anomaly.adapters import FixtureInvalidError, FixtureModelNotFound
from anomaly.calibration import CalibrationSetError
from anomaly.config import AnomalyConfig, ConfigValidationError
from anomaly.embeddings import EmbeddingFixtureError
from anomaly.engine import AnomalyEngine
from anomaly.models import DetectionLoadError, load_detection
from anomaly.scoring import ScoreContractError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="anomaly",
        description="ASTRA artifact + anomaly scoring (Phase 2 scaffold).",
    )
    parser.add_argument("--config", required=True, help="YAML configuration path")
    parser.add_argument("--detection", required=True, help="detection fixture JSON path")
    parser.add_argument(
        "--pretty", action="store_true", help="pretty-print the JSON result"
    )
    args = parser.parse_args(argv)

    try:
        config = AnomalyConfig.from_yaml(args.config)
    except ConfigValidationError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    try:
        detection = load_detection(args.detection)
        result = AnomalyEngine(config).score(detection)
    except (
        DetectionLoadError,
        FixtureModelNotFound,
        FixtureInvalidError,
        CalibrationSetError,
        EmbeddingFixtureError,
        ScoreContractError,
    ) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result.to_dict(), indent=2 if args.pretty else None, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())