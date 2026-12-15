"""Split-conformal calibration for real_probability (task R3, AC1).

The checked-in calibration fixture carries 10 points:
  REAL     p = 0.99, 0.92, 0.85, 0.60, 0.20   -> s = 1-p: 0.01..0.80
  ARTIFACT p = 0.02, 0.10, 0.25, 0.55, 0.90   -> s = p:   0.02..0.90
Sorted nonconformity: 0.01, 0.02, 0.08, 0.10, 0.15, 0.25, 0.40, 0.55,
0.80, 0.90 (n = 10). Quantiles follow k = ceil((n+1)(1-alpha)), clipped
to max(s) when k > n.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from anomaly.calibration import (
    LABEL_ARTIFACT,
    LABEL_REAL,
    CalibrationPoint,
    CalibrationSetError,
    calibrate,
    conformal_quantile,
    conformal_set,
    load_calibration_fixture,
)

from conftest import MODELS, config  # noqa: F401 (fixture)

POINTS = load_calibration_fixture(MODELS / "conformal_calibration.json")


# ---------------------------------------------------------------------------
# fixture loading and validation
# ---------------------------------------------------------------------------


def test_checked_in_fixture_loads_ten_points():
    assert len(POINTS) == 10
    assert {p.true_label for p in POINTS} == {LABEL_REAL, LABEL_ARTIFACT}
    assert all(0.0 <= p.real_probability <= 1.0 for p in POINTS)


def test_nonconformity_is_p_for_true_label():
    real = CalibrationPoint("h", LABEL_REAL, 0.99)
    artifact = CalibrationPoint("h", LABEL_ARTIFACT, 0.99)
    assert real.nonconformity == pytest.approx(0.01)
    assert artifact.nonconformity == pytest.approx(0.99)


def test_empty_calibration_set_raises(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"calibration": []}), encoding="utf-8")
    with pytest.raises(CalibrationSetError):
        load_calibration_fixture(empty)
    # And the quantile itself refuses an empty set - no silent fallback.
    with pytest.raises(CalibrationSetError):
        conformal_quantile([], 0.05)


def test_invalid_label_raises(tmp_path):
    bad = tmp_path / "bad_label.json"
    bad.write_text(
        json.dumps({"calibration": [{"feature_hash": "h", "true_label": "MAYBE", "real_probability": 0.5}]}),
        encoding="utf-8",
    )
    with pytest.raises(CalibrationSetError):
        load_calibration_fixture(bad)


def test_probability_out_of_range_raises(tmp_path):
    bad = tmp_path / "bad_prob.json"
    bad.write_text(
        json.dumps({"calibration": [{"feature_hash": "h", "true_label": "REAL", "real_probability": 1.5}]}),
        encoding="utf-8",
    )
    with pytest.raises(CalibrationSetError):
        load_calibration_fixture(bad)


def test_missing_calibration_fixture_raises(tmp_path):
    with pytest.raises(CalibrationSetError):
        load_calibration_fixture(tmp_path / "nope.json")


# ---------------------------------------------------------------------------
# quantile: exact values on the checked-in fixture
# ---------------------------------------------------------------------------


def test_quantile_exact_values():
    # alpha=0.05: k = ceil(11*0.95) = 11 > 10 -> conservative max(s) = 0.9
    assert conformal_quantile(POINTS, 0.05) == pytest.approx(0.9)
    # alpha=0.10: k = ceil(11*0.9) = 10 -> 10th smallest = 0.9
    assert conformal_quantile(POINTS, 0.10) == pytest.approx(0.9)
    # alpha=0.5: k = ceil(11*0.5) = 6 -> 6th smallest = 0.25
    assert conformal_quantile(POINTS, 0.5) == pytest.approx(0.25)
    # alpha=0.9: k = ceil(11*0.1) = 2 -> 2nd smallest = 0.02
    assert conformal_quantile(POINTS, 0.9) == pytest.approx(0.02)


def test_quantile_monotone_in_alpha():
    # Smaller alpha -> larger (or equal) quantile, strictly here.
    alphas = [0.9, 0.5, 0.1, 0.05]
    qs = [conformal_quantile(POINTS, a) for a in alphas]
    assert qs == sorted(qs)
    assert qs[0] < qs[-1]


def test_quantile_invalid_alpha_raises():
    with pytest.raises(CalibrationSetError):
        conformal_quantile(POINTS, 1.5)


# ---------------------------------------------------------------------------
# prediction set
# ---------------------------------------------------------------------------


def test_conformal_set_membership():
    # High p, wide quantile: only REAL survives both tests -> ("REAL",)
    assert conformal_set(0.97, 0.9) == (LABEL_REAL,)
    # Mid p, wide quantile: both labels -> sorted ("ARTIFACT", "REAL")
    assert conformal_set(0.5, 0.9) == (LABEL_ARTIFACT, LABEL_REAL)
    # Mid p, narrow quantile: empty -> argmax label added (never empty)
    assert conformal_set(0.5, 0.02) == (LABEL_REAL,)
    # Low p, narrow quantile: empty -> argmax ARTIFACT
    assert conformal_set(0.05, 0.02) == (LABEL_ARTIFACT,)
    # Low-mid p, mid quantile: ARTIFACT only
    assert conformal_set(0.3, 0.55) == (LABEL_ARTIFACT,)


def test_conformal_set_invalid_probability_raises():
    for bad in (1.5, -0.1, float("nan")):
        with pytest.raises(CalibrationSetError):
            conformal_set(bad, 0.9)


def test_alpha_changes_set_size_direction():
    # AC1: changing alpha changes the conformal_set size. Documented
    # direction: smaller alpha -> larger q -> larger (or equal) set,
    # monotonically non-decreasing as alpha decreases.
    p = 0.5
    alphas = [0.9, 0.5, 0.1, 0.05]
    sizes = [len(conformal_set(p, conformal_quantile(POINTS, a))) for a in alphas]
    assert sizes == [1, 1, 2, 2]
    assert sizes == sorted(sizes)
    assert sizes[2] > sizes[0]  # strict somewhere: 0.1 opens both labels


def test_calibrate_returns_conformal_result():
    result = calibrate(0.97, POINTS, 0.05)
    assert result.conformal_set == (LABEL_REAL,)
    assert result.quantile == pytest.approx(0.9)
    assert result.alpha == 0.05


def test_engine_demo_detection_conformal_set(config):
    # The demo detection's real_probability is 0.97 (checked-in fixture):
    # at alpha 0.05 the set is the singleton ("REAL",).
    from anomaly.engine import AnomalyEngine

    result = AnomalyEngine(config).score(_load("det_demo"))
    assert result.abstained is False
    assert result.conformal_set == (LABEL_REAL,)


def _load(name: str):
    from conftest import load_det

    return load_det(name)