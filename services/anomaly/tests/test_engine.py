"""Engine orchestration end-to-end (task R10, AC1).

Chain under test: feature_hash -> models -> scoring -> calibration ->
flags -> priority_inputs -> abstain -> emit. Each of the five named
fixture detections must produce its expected ScoreResult; the corrupt
fixture must abstain with the correct reason; the result must carry
every field of the R10 output contract.
"""

from __future__ import annotations

import math
from dataclasses import fields as dataclass_fields

import pytest

from anomaly.engine import AnomalyEngine
from anomaly.models import AbstainReason, ScoreResult

from conftest import config, load_det  # noqa: F401 (fixture)

R10_OUTPUT_FIELDS = {
    "detection_id",
    "feature_hash",
    "score_semantics_version",
    "model_versions",
    "real_probability",
    "anomaly_score",
    "ood_score",
    "uncertainty",
    "conformal_set",
    "embedding_reference_uri",
    "neighbors",
    "known_but_anomalous",
    "crowded_field_ambiguity",
    "priority_inputs",
    "abstained",
    "abstain_reason",
}


# ---------------------------------------------------------------------------
# the five named fixture detections (AC1)
# ---------------------------------------------------------------------------


def test_clean_high_anomaly_scores(config):
    result = AnomalyEngine(config).score(load_det("detection_clean_high_anomaly"))
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.96)
    assert result.anomaly_score == pytest.approx(0.87)
    assert result.ood_score == pytest.approx(0.10)
    assert result.conformal_set == ("REAL",)
    assert result.known_but_anomalous is False  # no crossmatch result
    assert result.crowded_field_ambiguity is False  # density 0.15 <= 0.6
    assert result.priority_input_source == "config"
    assert result.feature_hash is not None and len(result.feature_hash) == 64
    assert result.model_versions == config.model_versions
    assert result.config_hash == config.config_hash


def test_known_anomalous_flags_true(config):
    result = AnomalyEngine(config).score(load_det("detection_known_anomalous"))
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.94)
    assert result.anomaly_score == pytest.approx(0.91)
    # crossmatch p=0.997 >= 0.995 AND anomaly 0.91 >= 0.5 -> flag True.
    assert result.known_but_anomalous is True
    assert result.crowded_field_ambiguity is False
    assert result.conformal_set == ("REAL",)


def test_crowded_field_flags_true(config):
    result = AnomalyEngine(config).score(load_det("detection_crowded_field"))
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.71)
    assert result.anomaly_score == pytest.approx(0.62)
    # density 0.9 > 0.6 -> crowded; p=0.71 with q=0.9 opens both labels.
    assert result.crowded_field_ambiguity is True
    assert result.known_but_anomalous is False
    assert result.conformal_set == ("ARTIFACT", "REAL")


def test_ood_detection_scores_high_ood(config):
    result = AnomalyEngine(config).score(load_det("detection_ood"))
    assert result.abstained is False
    assert result.ood_score == pytest.approx(0.91)
    assert result.real_probability == pytest.approx(0.35)
    # p=0.35 with q=0.9: 1-p=0.65 <= 0.9 -> REAL; p <= 0.9 -> ARTIFACT.
    assert result.conformal_set == ("ARTIFACT", "REAL")
    assert result.known_but_anomalous is False
    assert result.crowded_field_ambiguity is False


def test_artifact_detection_low_real_probability(config):
    result = AnomalyEngine(config).score(load_det("detection_artifact"))
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.08)
    # p=0.08 with q=0.9: 1-p=0.92 > 0.9 (no REAL); p <= 0.9 -> ARTIFACT.
    assert result.conformal_set == ("ARTIFACT",)
    assert result.known_but_anomalous is False
    assert result.crowded_field_ambiguity is False


# ---------------------------------------------------------------------------
# abstention case (AC1) and the R6 preservation rule
# ---------------------------------------------------------------------------


def test_corrupt_detection_abstains_with_reason(config):
    result = AnomalyEngine(config).score(load_det("det_corrupt"))
    assert result.abstained is True
    assert result.abstain_reason is AbstainReason.CORRUPT_TENSOR
    # R6: model_versions and config_hash preserved on every abstention;
    # feature_hash is the documented exception for CORRUPT_TENSOR.
    assert result.model_versions == config.model_versions
    assert result.config_hash == config.config_hash
    assert result.feature_hash is None
    assert result.real_probability is None
    assert result.anomaly_score is None
    assert result.ood_score is None
    assert result.uncertainty == {}
    assert result.conformal_set is None
    assert result.neighbors == ()


def test_demo_detection_full_output(config):
    result = AnomalyEngine(config).score(load_det("det_demo"))
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.97)
    assert result.anomaly_score == pytest.approx(0.88)
    assert result.ood_score == pytest.approx(0.12)
    assert result.uncertainty == {
        "real_probability": pytest.approx(0.02),
        "anomaly_score": pytest.approx(0.05),
        "ood_score": pytest.approx(0.03),
    }
    assert result.conformal_set == ("REAL",)
    assert result.priority_input_source == "fixture"
    assert result.priority_inputs is not None
    assert result.priority_inputs.class_utility == pytest.approx(0.7)


def test_score_result_carries_all_r10_fields():
    emitted = {f.name for f in dataclass_fields(ScoreResult)}
    assert R10_OUTPUT_FIELDS <= emitted
    # to_dict must project every emitted field (plus priority_input_source).
    from conftest import CONFIG_PATH  # noqa: F401

    from anomaly.config import AnomalyConfig

    cfg = AnomalyConfig.from_yaml(CONFIG_PATH)
    payload = AnomalyEngine(cfg).score(load_det("det_demo")).to_dict()
    # The four score fields project into the parent section 4.5 scores
    # block; every other R10 field is a top-level emitted key.
    scores_fields = {"real_probability", "anomaly_score", "ood_score", "score_semantics_version"}
    for key in R10_OUTPUT_FIELDS - scores_fields:
        assert key in payload, key
    for key in scores_fields:
        assert key in payload["scores"], key


def test_scoring_is_deterministic(config):
    engine = AnomalyEngine(config)
    first = engine.score(load_det("det_demo"))
    second = engine.score(load_det("det_demo"))
    assert first.to_dict() == second.to_dict()
    assert first.feature_hash == second.feature_hash


def test_scores_never_nan_or_out_of_range(config):
    for name in ("detection_clean_high_anomaly", "detection_known_anomalous",
                 "detection_crowded_field", "detection_ood", "detection_artifact",
                 "det_demo"):
        result = AnomalyEngine(config).score(load_det(name))
        for value in (result.real_probability, result.anomaly_score, result.ood_score):
            assert value is not None
            assert math.isfinite(value)
            assert 0.0 <= value <= 1.0
        for value in result.uncertainty.values():
            assert math.isfinite(value) and value >= 0.0


def test_load_detection_lists_every_missing_field():
    from pathlib import Path

    from anomaly.models import DetectionLoadError, load_detection

    from conftest import DETECTIONS

    with pytest.raises(DetectionLoadError) as excinfo:
        load_detection(DETECTIONS / "det_bad_load.json")
    assert "detection_id" in str(excinfo.value)


def test_load_detection_missing_file_raises():
    from pathlib import Path

    from anomaly.models import DetectionLoadError, load_detection

    with pytest.raises(DetectionLoadError):
        load_detection(Path("does/not/exist.json"))