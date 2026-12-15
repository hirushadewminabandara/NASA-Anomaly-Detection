"""Fixture-backed P(real) adapter (task R1).

Phase 1 specification section 3 pins "one versioned model, not the
parent five-member ensemble" for real/bogus. The fixture file stands in
for that model's artifact in this scaffold; the protocol
(``anomaly.interfaces.RealBogusModel``) is what a real model will
implement later.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from anomaly.adapters import load_model_fixture
from anomaly.models import RealBogusResult


class FixtureRealBogusModel:
    """Reads ``realbogus_<feature_hash>.json`` from the fixture models
    directory. Reports the fixture's own model_version (mismatch
    detection is the engine's job, task R6)."""

    def __init__(self, fixtures_dir: str | Path, feature_hash: str) -> None:
        self.fixtures_dir = Path(fixtures_dir)
        self.feature_hash = feature_hash

    def score(self, features: Mapping[str, Any]) -> RealBogusResult:
        fx = load_model_fixture(self.fixtures_dir, "realbogus", self.feature_hash)
        return RealBogusResult(
            score=fx["score"],
            uncertainty=fx["uncertainty"],
            model_version=fx["model_version"],
            feature_hash=self.feature_hash,
        )