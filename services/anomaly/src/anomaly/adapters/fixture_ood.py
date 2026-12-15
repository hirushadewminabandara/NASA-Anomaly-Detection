"""Fixture-backed OOD adapter (task R1).

The OOD score measures distance from model training support (parent
section 6.1) and feeds abstention and drift monitoring. The fixture
file stands in for the model's artifact in this scaffold.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from anomaly.adapters import load_model_fixture
from anomaly.models import OODResult


class FixtureOODModel:
    """Reads ``ood_<feature_hash>.json`` from the fixture models
    directory. Reports the fixture's own model_version (mismatch
    detection is the engine's job, task R6)."""

    def __init__(self, fixtures_dir: str | Path, feature_hash: str) -> None:
        self.fixtures_dir = Path(fixtures_dir)
        self.feature_hash = feature_hash

    def score(self, features: Mapping[str, Any]) -> OODResult:
        fx = load_model_fixture(self.fixtures_dir, "ood", self.feature_hash)
        return OODResult(
            score=fx["score"],
            uncertainty=fx["uncertainty"],
            model_version=fx["model_version"],
            feature_hash=self.feature_hash,
        )