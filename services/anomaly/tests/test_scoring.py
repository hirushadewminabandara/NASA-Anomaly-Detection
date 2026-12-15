"""Score assembly and contract validation (task R10/R11).

validate_results enforces the documented adapter contract (finite, score
in [0, 1], uncertainty finite and >= 0); uncertainty_block keys the
per-score uncertainty by the parent section 4.5 score names.
"""

from __future__ import annotations

import pytest

from anomaly.models import SCORES_BLOCK_FIELDS, AnomalyResult, OODResult, RealBogusResult, ScoreResult
from anomaly.scoring import ScoreContractError, uncertainty_block, validate_results

RB = RealBogusResult(0.97, 0.02, "v1", "h" * 64)
AN = AnomalyResult(0.88, 0.05, "v2", "h" * 64)
OOD = OODResult(0.12, 0.03, "v3", "h" * 64)


def test_valid_results_pass():
    assert validate_results(RB, AN, OOD) is None


def test_score_out_of_range_raises():
    with pytest.raises(ScoreContractError) as excinfo:
        validate_results(RealBogusResult(1.5, 0.02, "v1", "h" * 64), None, None)
    assert "real_bogus.score" in str(excinfo.value)


def test_nan_score_raises():
    with pytest.raises(ScoreContractError):
        validate_results(None, AnomalyResult(float("nan"), 0.05, "v2", "h" * 64), None)


def test_negative_uncertainty_raises():
    with pytest.raises(ScoreContractError) as excinfo:
        validate_results(None, None, OODResult(0.12, -0.01, "v3", "h" * 64))
    assert "ood.uncertainty" in str(excinfo.value)


def test_bool_score_raises():
    with pytest.raises(ScoreContractError):
        validate_results(RealBogusResult(True, 0.02, "v1", "h" * 64), None, None)


def test_uncertainty_block_keys_match_score_names():
    block = uncertainty_block(RB, AN, OOD)
    assert set(block) == {"real_probability", "anomaly_score", "ood_score"}
    assert block == {"real_probability": 0.02, "anomaly_score": 0.05, "ood_score": 0.03}


def test_uncertainty_block_empty_on_abstain_paths():
    assert uncertainty_block(None, None, None) == {}


def test_scores_block_projection_excludes_priority():
    # The parent section 4.5 scores block carries priority too, but that
    # is the triage module's output; this module projects four fields.
    result = ScoreResult(
        detection_id="det-x",
        feature_hash="h" * 64,
        score_semantics_version="v",
        model_versions=None,
        real_probability=0.97,
        anomaly_score=0.88,
        ood_score=0.12,
        uncertainty={},
        conformal_set=("REAL",),
        embedding_reference_uri=None,
        neighbors=(),
        known_but_anomalous=False,
        crowded_field_ambiguity=None,
        priority_inputs=None,
        abstained=False,
        abstain_reason=None,
    )
    scores = result.to_dict()["scores"]
    assert set(scores) == set(SCORES_BLOCK_FIELDS)
    assert "priority" not in scores
    assert tuple(SCORES_BLOCK_FIELDS) == (
        "real_probability",
        "anomaly_score",
        "ood_score",
        "score_semantics_version",
    )


def test_no_probability_named_field_except_real_probability():
    # R11: the only *probability* field in the emitted result is the
    # calibrated real_probability.
    import dataclasses

    names = [f.name for f in dataclasses.fields(ScoreResult)]
    probability_names = [n for n in names if "probability" in n]
    assert probability_names == ["real_probability"]
    emitted = ScoreResult(
        detection_id="det-x",
        feature_hash="h" * 64,
        score_semantics_version="v",
        model_versions=None,
        real_probability=0.5,
        anomaly_score=0.5,
        ood_score=0.5,
        uncertainty={},
        conformal_set=None,
        embedding_reference_uri=None,
        neighbors=(),
        known_but_anomalous=False,
        crowded_field_ambiguity=None,
        priority_inputs=None,
        abstained=True,
        abstain_reason=None,
    ).to_dict()
    emitted_probability_keys = [k for k in emitted if "probability" in k]
    assert emitted_probability_keys == []  # lives under scores.real_probability
    assert "real_probability" in emitted["scores"]