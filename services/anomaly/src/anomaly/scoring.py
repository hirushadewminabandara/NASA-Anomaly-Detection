"""Score assembly and validation (task R10, step 3 of the output chain:
feature_hash -> models -> scoring -> calibration -> flags ->
priority_inputs -> abstain -> emit).

This module validates the adapters' raw outputs against the documented
contract (finite, score in [0, 1], uncertainty finite and >= 0) and
assembles the uncertainty block. It never renames or repurposes a score:
anomaly_score stays ranking-only (parent section 6.1, task R11).
"""

from __future__ import annotations

import math

from anomaly.models import AnomalyResult, OODResult, RealBogusResult


class ScoreContractError(ValueError):
    """Raised when an adapter output violates the documented contract
    (out-of-range, NaN/Inf, or negative uncertainty)."""


def _check(name: str, score: float, uncertainty: float) -> None:
    for label, value in ((f"{name}.score", score), (f"{name}.uncertainty", uncertainty)):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ScoreContractError(f"{label}: must be a number, got {value!r}")
        if not math.isfinite(float(value)):
            raise ScoreContractError(f"{label}: NaN/Inf is invalid (Appendix B.3)")
    if not (0.0 <= float(score) <= 1.0):
        raise ScoreContractError(f"{name}.score: must be within [0, 1], got {score}")
    if float(uncertainty) < 0.0:
        raise ScoreContractError(f"{name}.uncertainty: must be >= 0, got {uncertainty}")


def validate_results(
    real_bogus: RealBogusResult | None,
    anomaly: AnomalyResult | None,
    ood: OODResult | None,
) -> None:
    """Validate whichever results were produced (None on abstain paths)."""
    if real_bogus is not None:
        _check("real_bogus", real_bogus.score, real_bogus.uncertainty)
    if anomaly is not None:
        _check("anomaly", anomaly.score, anomaly.uncertainty)
    if ood is not None:
        _check("ood", ood.score, ood.uncertainty)


def uncertainty_block(
    real_bogus: RealBogusResult | None,
    anomaly: AnomalyResult | None,
    ood: OODResult | None,
) -> dict[str, float]:
    """Per-score uncertainty keyed by the parent section 4.5 score
    names. Empty on abstain paths (no score is emitted)."""
    block: dict[str, float] = {}
    if real_bogus is not None:
        block["real_probability"] = float(real_bogus.uncertainty)
    if anomaly is not None:
        block["anomaly_score"] = float(anomaly.uncertainty)
    if ood is not None:
        block["ood_score"] = float(ood.uncertainty)
    return block