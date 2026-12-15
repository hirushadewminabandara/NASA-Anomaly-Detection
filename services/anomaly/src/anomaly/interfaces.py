"""Model protocols for the artifact and anomaly scoring scaffold (task R1).

Each protocol method takes the detection feature vector and returns a
result carrying score (0..1), uncertainty, model_version and
feature_hash. The Phase 1 specification section 3 pins one versioned
model per task (real/bogus: "one versioned model, not the parent
five-member ensemble"; anomaly: "one isolation forest, 500 trees, 128
engineered features ... ranking-only anomaly score"). Real ML models
arrive in a later phase; this scaffold ships fixture-backed adapters
only (task SCOPE: no training, no pixels, no catalogs, no persistence).
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable

from anomaly.models import AnomalyResult, OODResult, RealBogusResult


@runtime_checkable
class RealBogusModel(Protocol):
    """Estimates P(real): the probability a detection is astrophysical
    rather than a detector/subtraction artifact (parent section 6.1)."""

    def score(self, features: Mapping[str, Any]) -> RealBogusResult: ...


@runtime_checkable
class AnomalyModel(Protocol):
    """Estimates the ranking-only anomaly score A: relative departure
    from the reference population in a declared survey/filter/domain
    (parent section 6.1). Never a probability (task R11)."""

    def score(self, features: Mapping[str, Any]) -> AnomalyResult: ...


@runtime_checkable
class OODModel(Protocol):
    """Estimates the OOD score: distance from model training support
    (parent section 6.1), used for abstention and drift monitoring."""

    def score(self, features: Mapping[str, Any]) -> OODResult: ...