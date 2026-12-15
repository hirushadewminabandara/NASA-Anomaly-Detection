"""Science-review flags (tasks R7, R8, AC1).

known_but_anomalous: True only when a crossmatch result is present AND
known_object_probability >= known_probability_min (provisional 0.995)
AND anomaly_score >= anomaly_min (provisional 0.5). Any None input is
False - no flag without evidence.

crowded_field_ambiguity: tri-state. True when local_density exceeds the
config-driven threshold (strict >), False when it does not, None when
the density is unavailable.
"""

from __future__ import annotations

import pytest

from anomaly.flags import crowded_field_ambiguity, known_but_anomalous
from anomaly.models import CrossmatchInput

from conftest import config  # noqa: F401 (fixture)

KMIN = 0.995
AMIN = 0.50


def _xmatch(prob: float) -> CrossmatchInput:
    return CrossmatchInput(known_object_probability=prob, raw={"known_object_probability": prob})


# ---------------------------------------------------------------------------
# known_but_anomalous (R7)
# ---------------------------------------------------------------------------


def test_true_when_both_conditions_met():
    assert known_but_anomalous(_xmatch(0.997), 0.88, known_probability_min=KMIN, anomaly_min=AMIN) is True
    # Exact boundaries are inclusive (>=).
    assert known_but_anomalous(_xmatch(KMIN), AMIN, known_probability_min=KMIN, anomaly_min=AMIN) is True


def test_false_when_only_one_condition_met():
    # Known but not anomalous.
    assert known_but_anomalous(_xmatch(0.999), 0.3, known_probability_min=KMIN, anomaly_min=AMIN) is False
    # Anomalous but not known.
    assert known_but_anomalous(_xmatch(0.9), 0.9, known_probability_min=KMIN, anomaly_min=AMIN) is False


def test_false_without_crossmatch_result():
    assert known_but_anomalous(None, 0.9, known_probability_min=KMIN, anomaly_min=AMIN) is False


def test_false_without_anomaly_score():
    assert known_but_anomalous(_xmatch(0.999), None, known_probability_min=KMIN, anomaly_min=AMIN) is False


def test_thresholds_are_config_driven():
    # Same inputs, different configured thresholds -> different outcome.
    args = (_xmatch(0.99), 0.6)
    assert known_but_anomalous(*args, known_probability_min=0.995, anomaly_min=0.5) is False
    assert known_but_anomalous(*args, known_probability_min=0.98, anomaly_min=0.5) is True
    assert known_but_anomalous(*args, known_probability_min=0.995, anomaly_min=0.7) is False


def test_engine_known_anomalous_fixture_flags_true(config):
    from anomaly.engine import AnomalyEngine

    from conftest import load_det

    result = AnomalyEngine(config).score(load_det("det_known_anomalous"))
    assert result.abstained is False
    # crossmatch p=0.997 >= 0.995 and anomaly fixture score 0.88 >= 0.5.
    assert result.known_but_anomalous is True


def test_engine_demo_detection_flag_false(config):
    from anomaly.engine import AnomalyEngine

    from conftest import load_det

    result = AnomalyEngine(config).score(load_det("det_demo"))
    # No crossmatch result -> False even with a high anomaly score.
    assert result.known_but_anomalous is False


# ---------------------------------------------------------------------------
# crowded_field_ambiguity (R8, tri-state)
# ---------------------------------------------------------------------------


def test_crowded_true_above_threshold():
    assert crowded_field_ambiguity(0.9, 0.6) is True


def test_crowded_false_below_threshold():
    assert crowded_field_ambiguity(0.3, 0.6) is False


def test_crowded_strict_comparison_at_threshold():
    # Exactly at the threshold is NOT crowded (strict >), documented.
    assert crowded_field_ambiguity(0.6, 0.6) is False


def test_crowded_none_when_density_unavailable():
    assert crowded_field_ambiguity(None, 0.6) is None


def test_engine_crowded_and_no_density_fixtures(config):
    from anomaly.engine import AnomalyEngine

    from conftest import load_det

    crowded = AnomalyEngine(config).score(load_det("det_crowded"))
    assert crowded.crowded_field_ambiguity is True  # density 0.9 > 0.6

    no_density = AnomalyEngine(config).score(load_det("det_no_density"))
    assert no_density.crowded_field_ambiguity is None  # density unavailable

    demo = AnomalyEngine(config).score(load_det("det_demo"))
    assert demo.crowded_field_ambiguity is False  # density 0.2 <= 0.6