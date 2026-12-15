"""Fixture-backed anomaly adapter (task R1, R11).

Phase 1 specification section 3 pins "one isolation forest, 500 trees,
128 engineered features" producing a ranking-only anomaly score. The
fixture file stands in for that model's artifact; the score is NEVER a
probability (parent section 6.1, task R11).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from anomaly.adapters import load_model_fixture
from anomaly.models import AnomalyResult


class FixtureAnomalyModel:
    """Reads ``anomaly_<feature_hash>.json`` from the fixture models
    directory. Reports the fixture's own model_version (mismatch
    detection is the engine's job, task R6)."""

    def __init__(self, fixtures_dir: str | Path, feature_hash: str) -> None:
        self.fixtures_dir = Path(fixtures_dir)
        self.feature_hash = feature_hash

    def score(self, features: Mapping[str, Any]) -> AnomalyResult:
        fx = load_model_fixture(self.fixtures_dir, "anomaly", self.feature_hash)
        return AnomalyResult(
            score=fx["score"],
            uncertainty=fx["uncertainty"],
            model_version=fx["model_version"],
            feature_hash=self.feature_hash,
        )