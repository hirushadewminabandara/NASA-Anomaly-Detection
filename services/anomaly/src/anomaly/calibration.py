"""Split-conformal calibration for real_probability (task R3).

Method (documented, provisional - Appendix B.6 calibration owner
applies): binary split conformal prediction over the calibration
fixture's (feature_hash, true_label, real_probability) tuples.

- Nonconformity score of a calibration point: s = 1 - p_true_label,
  where p_true_label is the model probability of the TRUE label
  (s = 1 - real_probability for REAL, s = real_probability for
  ARTIFACT).
- Quantile: k = ceil((n + 1) * (1 - alpha)); q is the k-th smallest
  score. When k > n the finite-sample convention q = max(s) applies
  (conservative; guarantees marginal coverage at small n).
- Prediction set for a new real_probability p: {REAL if 1 - p <= q,
  ARTIFACT if p <= q}. If the set is empty, the argmax label is added
  (documented: the emitted set is never empty).

Direction (AC-tested): smaller alpha -> larger q -> larger (or equal)
conformal set, monotonically non-decreasing in 1/alpha.

Parent section 4.5 carries conformal_set only inside
provisional_classification (a different module's output); the scores
block has no conformal_set field. This scaffold emits it as a typed
output; the gap is recorded in TODO.md (E2).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anomaly.models import ConformalResult

LABEL_REAL = "REAL"
LABEL_ARTIFACT = "ARTIFACT"
VALID_LABELS = (LABEL_REAL, LABEL_ARTIFACT)


class CalibrationSetError(ValueError):
    """Raised for an empty or invalid calibration fixture (documented
    error; never a silent fallback)."""


@dataclass(frozen=True)
class CalibrationPoint:
    feature_hash: str
    true_label: str
    real_probability: float

    @property
    def nonconformity(self) -> float:
        p = self.real_probability
        return 1.0 - p if self.true_label == LABEL_REAL else p


def load_calibration_fixture(path: str | Path) -> list[CalibrationPoint]:
    """Load and validate the calibration fixture. Raises
    CalibrationSetError on: unreadable file, empty calibration list, or
    any point with a bad label or non-finite / out-of-range probability.
    """
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalibrationSetError(f"{path}: cannot read calibration fixture: {exc}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("calibration"), list):
        raise CalibrationSetError(f"{path}: fixture must carry a 'calibration' array")
    points_raw: list[Any] = raw["calibration"]
    if not points_raw:
        raise CalibrationSetError(f"{path}: calibration set is empty (documented error, no fallback)")

    points: list[CalibrationPoint] = []
    for i, item in enumerate(points_raw):
        if not isinstance(item, dict):
            raise CalibrationSetError(f"{path}: calibration[{i}] must be an object")
        fh = item.get("feature_hash")
        label = item.get("true_label")
        prob = item.get("real_probability")
        if not isinstance(fh, str) or not fh:
            raise CalibrationSetError(f"{path}: calibration[{i}].feature_hash must be a non-empty string")
        if label not in VALID_LABELS:
            raise CalibrationSetError(
                f"{path}: calibration[{i}].true_label must be one of {VALID_LABELS}, got {label!r}"
            )
        if not isinstance(prob, (int, float)) or isinstance(prob, bool):
            raise CalibrationSetError(f"{path}: calibration[{i}].real_probability must be a number")
        prob = float(prob)
        if not math.isfinite(prob) or not (0.0 <= prob <= 1.0):
            raise CalibrationSetError(
                f"{path}: calibration[{i}].real_probability must be finite and within [0, 1]"
            )
        points.append(CalibrationPoint(feature_hash=fh, true_label=label, real_probability=prob))
    return points


def conformal_quantile(points: list[CalibrationPoint], alpha: float) -> float:
    """Finite-sample split-conformal quantile q at level 1 - alpha."""
    if not points:
        raise CalibrationSetError("cannot compute a quantile from an empty calibration set")
    if not (0.0 <= alpha <= 1.0):
        raise CalibrationSetError(f"alpha must be within [0, 1], got {alpha}")
    scores = sorted(p.nonconformity for p in points)
    n = len(scores)
    k = math.ceil((n + 1) * (1.0 - alpha))
    if k > n:
        return scores[-1]  # conservative finite-sample convention
    return scores[k - 1]


def conformal_set(real_probability: float, quantile: float) -> tuple[str, ...]:
    """Prediction set for one real_probability; never empty (argmax
    label added when both membership tests fail). Order: sorted."""
    if not math.isfinite(real_probability) or not (0.0 <= real_probability <= 1.0):
        raise CalibrationSetError(
            f"real_probability must be finite and within [0, 1], got {real_probability}"
        )
    members = []
    if 1.0 - real_probability <= quantile:
        members.append(LABEL_REAL)
    if real_probability <= quantile:
        members.append(LABEL_ARTIFACT)
    if not members:
        members.append(LABEL_REAL if real_probability >= 0.5 else LABEL_ARTIFACT)
    return tuple(sorted(members))


def calibrate(real_probability: float, points: list[CalibrationPoint], alpha: float) -> ConformalResult:
    """Full R3 pipeline: quantile over the fixture, then the set for
    this detection's real_probability."""
    q = conformal_quantile(points, alpha)
    return ConformalResult(conformal_set=conformal_set(real_probability, q), quantile=q, alpha=alpha)