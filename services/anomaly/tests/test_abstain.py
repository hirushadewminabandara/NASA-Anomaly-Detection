"""Abstention checks (task R6): the four documented reasons, the check
helpers, and the engine-level preservation guarantees.

R6 preservation rule under test: every abstained ScoreResult carries the
config-pinned model_versions and the config_hash; feature_hash is
preserved except for CORRUPT_TENSOR, where NaN cannot enter a canonical
payload (Appendix B.3) and the hash is undefined.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from anomaly.abstain import (
    check_corrupt_tensor,
    check_distribution_shift,
    check_insufficient_input,
    check_model_mismatch,
    find_nonfinite,
    flatten_numeric,
)
from anomaly.engine import AnomalyEngine
from anomaly.models import AbstainReason

from conftest import (
    DEMO_SCORES,
    config,  # noqa: F401 (fixture)
    load_det,
    write_all_model_fixtures,
)

BOUNDS = {"sharpness": (0.0, 1.0), "combined_snr": (0.0, 1000.0)}


# ---------------------------------------------------------------------------
# helper-level checks
# ---------------------------------------------------------------------------


def test_find_nonfinite_reports_dotted_paths():
    features = {"cutout": {"sharpness": float("nan")}, "photometry": {"snr": float("inf")}}
    assert find_nonfinite(features) == ["cutout.sharpness", "photometry.snr"]
    assert find_nonfinite({"a": [1.0, float("nan")]}) == ["a[1]"]
    assert find_nonfinite({"a": 1.0, "b": {"c": 2.0}}) == []


def test_flatten_numeric_leaves_ints_and_skips_arrays():
    features = {
        "g": {"x": 1, "y": 2.5, "arr": [9.0, 9.0], "s": "text"},
        "h": {"x": 3.0},
    }
    # Leaf "x" collides across groups: sorted-key order keeps the first.
    assert flatten_numeric(features) == {"x": 1.0, "y": 2.5}


def test_check_corrupt_tensor():
    assert check_corrupt_tensor({"a": {"b": float("nan")}}) is AbstainReason.CORRUPT_TENSOR
    assert check_corrupt_tensor({"a": 1.0}) is None


def test_check_insufficient_input():
    required = ("cutout", "photometry", "lightcurve")
    assert check_insufficient_input({"cutout": {"a": 1}, "photometry": {}}, required) == [
        "photometry",
        "lightcurve",
    ]
    assert check_insufficient_input({"cutout": {}, "photometry": {}, "lightcurve": {}}, required) == [
        "cutout",
        "photometry",
        "lightcurve",
    ]
    assert check_insufficient_input({"cutout": {"a": 1}, "photometry": {"b": 2}, "lightcurve": {"c": 3}}, required) == []


def test_check_feature_schema_missing_required_field():
    from anomaly.abstain import check_feature_schema

    groups = ("cutout", "photometry", "lightcurve")
    bounds = {"sharpness": (0.0, 1.0), "combined_snr": (0.0, 1000.0)}
    good = {"cutout": {"sharpness": 0.5}, "photometry": {"combined_snr": 10.0}, "lightcurve": {"depth": 0.01}}
    assert check_feature_schema(good, groups, bounds) is None
    # Missing declared (required) field.
    missing = {"cutout": {}, "photometry": {"combined_snr": 10.0}, "lightcurve": {"depth": 0.01}}
    assert check_feature_schema(missing, groups, bounds) is AbstainReason.CORRUPT_TENSOR
    # Non-numeric value for a declared field.
    text = {"cutout": {"sharpness": "high"}, "photometry": {"combined_snr": 10.0}, "lightcurve": {"depth": 0.01}}
    assert check_feature_schema(text, groups, bounds) is AbstainReason.CORRUPT_TENSOR
    # Wrong shape: a required group that is not a mapping.
    wrong_shape = {"cutout": "not-a-mapping", "photometry": {"combined_snr": 10.0}, "lightcurve": {"depth": 0.01}}
    assert check_feature_schema(wrong_shape, groups, bounds) is AbstainReason.CORRUPT_TENSOR


def test_check_distribution_shift_both_directions():
    above = {"sharpness": 1.4, "combined_snr": 10.0}
    below = {"sharpness": -0.2, "combined_snr": 10.0}
    inside = {"sharpness": 0.5, "combined_snr": 100.0}
    assert check_distribution_shift(above, BOUNDS) == ["sharpness"]
    assert check_distribution_shift(below, BOUNDS) == ["sharpness"]
    assert check_distribution_shift(inside, BOUNDS) == []
    # Features absent from bounds are not checked.
    assert check_distribution_shift({"unbounded": 1e9}, BOUNDS) == []


def test_check_model_mismatch():
    pinned = {"real_bogus": "v1", "anomaly": "v2", "ood": "v3"}
    assert check_model_mismatch({"real_bogus": "v1", "anomaly": "v2", "ood": "v3"}, pinned) == []
    assert check_model_mismatch({"real_bogus": "v1", "anomaly": "WRONG", "ood": "v3"}, pinned) == ["anomaly"]
    # A model absent from `reported` has no reported version to compare;
    # only REPORTED versions are checked. The engine always scores all
    # three adapters before this check, so the case cannot occur in the
    # chain (documented contract).
    assert check_model_mismatch({"real_bogus": "v1", "anomaly": "v2"}, pinned) == []


# ---------------------------------------------------------------------------
# engine-level abstentions and the R6 preservation rule
# ---------------------------------------------------------------------------


def _assert_abstained(result, reason, feature_hash_preserved):
    assert result.abstained is True
    assert result.abstain_reason is reason
    assert result.model_versions is not None
    assert result.config_hash is not None
    assert result.real_probability is None
    assert result.anomaly_score is None
    assert result.ood_score is None
    assert result.uncertainty == {}
    assert result.conformal_set is None
    assert result.embedding_reference_uri is None
    assert result.neighbors == ()
    assert result.known_but_anomalous is False
    assert result.crowded_field_ambiguity is None
    assert result.priority_inputs is None
    if feature_hash_preserved:
        assert result.feature_hash is not None
        assert len(result.feature_hash) == 64
    else:
        assert result.feature_hash is None


def test_corrupt_tensor_abstains_and_preserves_versions(config):
    result = AnomalyEngine(config).score(load_det("det_corrupt"))
    _assert_abstained(result, AbstainReason.CORRUPT_TENSOR, feature_hash_preserved=False)


def test_missing_required_field_abstains_corrupt_tensor(config):
    # AC1: CORRUPT_TENSOR - missing required field -> abstain. The
    # fixture omits sharpness although feature_bounds declares it. All
    # values are finite, so the hash IS computable and preserved (the
    # None-hash exception applies only to NaN/Inf).
    result = AnomalyEngine(config).score(load_det("det_corrupt_missing_field"))
    assert result.abstained is True
    assert result.abstain_reason is AbstainReason.CORRUPT_TENSOR
    assert result.feature_hash is not None
    assert len(result.feature_hash) == 64
    assert result.model_versions == config.model_versions
    assert result.config_hash == config.config_hash
    assert result.real_probability is None


def test_distribution_shift_above_max_bound_abstains(config):
    result = AnomalyEngine(config).score(load_det("det_shift"))
    # combined_snr 5000 > the configured max 1000.
    _assert_abstained(result, AbstainReason.DISTRIBUTION_SHIFT, feature_hash_preserved=True)


def test_insufficient_input_missing_group_abstains(config):
    # det_missing_group has no lightcurve block.
    result = AnomalyEngine(config).score(load_det("det_missing_group"))
    _assert_abstained(result, AbstainReason.INSUFFICIENT_INPUT, feature_hash_preserved=True)


def test_model_mismatch_abstains(config, tmp_path):
    det = load_det("det_mismatch")
    wrong = {key: "wrong-v9.9.9" for key in ("real_bogus", "anomaly", "ood")}
    write_all_model_fixtures(config, det, DEMO_SCORES, versions=wrong, models_dir=tmp_path)
    engine = AnomalyEngine(replace(config, models_dir=tmp_path))
    result = engine.score(det)
    _assert_abstained(result, AbstainReason.MODEL_MISMATCH, feature_hash_preserved=True)


def test_strict_policy_shifts_artifact_detection(config):
    # The same fixture scores under the default policy but abstains under
    # policy_abstain_strict (tighter feature bounds) - config-driven
    # thresholds, no code change (R14).
    from anomaly.config import AnomalyConfig
    from conftest import POLICIES

    strict = AnomalyConfig.from_yaml(POLICIES / "policy_abstain_strict.yaml")
    det = load_det("detection_artifact")
    result = AnomalyEngine(strict).score(det)
    _assert_abstained(result, AbstainReason.DISTRIBUTION_SHIFT, feature_hash_preserved=True)


def test_clean_detection_scores_under_strict_policy(config):
    from anomaly.config import AnomalyConfig
    from conftest import POLICIES

    strict = AnomalyConfig.from_yaml(POLICIES / "policy_abstain_strict.yaml")
    det = load_det("detection_clean_high_anomaly")
    result = AnomalyEngine(strict).score(det)
    assert result.abstained is False
    assert result.real_probability == pytest.approx(0.96)