"""Canonical-JSON rules (Appendix B.3) and feature-hash determinism (task R4)."""

from __future__ import annotations

import math

import pytest

from anomaly.feature_hash import (
    CanonicalizationError,
    canonical_json,
    canonical_sha256,
    compute_feature_hash,
)

from conftest import DEMO_FEATURE_HASH, config, load_det  # noqa: F401 (fixture)

VERSIONS = {"real_bogus": "v1", "anomaly": "v2", "ood": "v3"}


def _payload(**overrides):
    base = dict(
        detection_id="det-x",
        features={"a": 1.0},
        model_versions=dict(VERSIONS),
        schema_version="s1",
        numeric_rule_version="n1",
    )
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# canonical_json: the Appendix B.3 rules, one rule per test
# ---------------------------------------------------------------------------


def test_canonical_json_sorts_object_keys():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_canonical_json_preserves_array_order():
    assert canonical_json([3, 1, 2]) == "[3,1,2]"


def test_canonical_json_bool_before_int_and_null():
    # bool is checked before int so True never serializes as 1.
    assert canonical_json(True) == "true"
    assert canonical_json(False) == "false"
    assert canonical_json(1) == "1"
    assert canonical_json(None) == "null"
    assert canonical_json({"t": True, "i": 1, "n": None}) == '{"i":1,"n":null,"t":true}'


def test_canonical_json_twelve_significant_digits_half_even():
    # The AC's exact example: 0.123456789012345 -> 0.123456789012.
    assert canonical_json(0.123456789012345) == "0.123456789012"
    # 13 significant digits, exactly halfway at the 13th -> ROUND_HALF_EVEN
    # keeps the even last digit (2).
    assert canonical_json(0.1234567890125) == "0.123456789012"
    # Short representations are untouched.
    assert canonical_json(1.0) == "1.0"
    assert canonical_json(0.5) == "0.5"
    # pi: 16 sig digits -> 12 sig digits.
    assert canonical_json(math.pi) == "3.14159265359"


def test_canonical_json_negative_zero_is_zero():
    assert canonical_json(-0.0) == "0.0"
    assert canonical_json({"z": -0.0}) == '{"z":0.0}'


def test_canonical_json_nfc_normalization():
    # "A" + combining ring above (NFD) canonicalizes to U+00C5 (NFC).
    assert canonical_json("A\u030a") == canonical_json("\u00c5") == '"\u00c5"'


def test_canonical_json_rejects_nan_and_inf():
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(CanonicalizationError):
            canonical_json(bad)
        with pytest.raises(CanonicalizationError):
            canonical_json({"nested": [bad]})


def test_canonical_json_rejects_non_string_keys():
    with pytest.raises(CanonicalizationError):
        canonical_json({1: "x"})


def test_canonical_json_rejects_non_json_types():
    with pytest.raises(CanonicalizationError):
        canonical_json(object())
    with pytest.raises(CanonicalizationError):
        canonical_json({"s": {1, 2, 3}})


# ---------------------------------------------------------------------------
# canonical_sha256
# ---------------------------------------------------------------------------


def test_canonical_sha256_is_deterministic_64_hex():
    h1 = canonical_sha256({"b": 1, "a": [1, 2.0]})
    h2 = canonical_sha256({"a": [1, 2.0], "b": 1})
    assert h1 == h2
    assert len(h1) == 64
    int(h1, 16)  # valid lowercase hex


# ---------------------------------------------------------------------------
# compute_feature_hash: reproducibility and sensitivity (task R4)
# ---------------------------------------------------------------------------


def test_feature_hash_identical_input_twice_identical_hash():
    h1 = compute_feature_hash(**_payload())
    h2 = compute_feature_hash(**_payload())
    assert h1 == h2
    assert len(h1) == 64


@pytest.mark.parametrize(
    "field",
    ["detection_id", "features", "model_versions", "schema_version", "numeric_rule_version"],
)
def test_feature_hash_changes_when_any_payload_field_changes(field):
    base = compute_feature_hash(**_payload())
    overrides = {
        "detection_id": "det-y",
        "features": {"a": 2.0},
        "model_versions": {"real_bogus": "v1", "anomaly": "v2", "ood": "OTHER"},
        "schema_version": "s2",
        "numeric_rule_version": "n2",
    }
    other = compute_feature_hash(**_payload(**{field: overrides[field]}))
    assert other != base


def test_feature_hash_is_key_order_invariant():
    h1 = compute_feature_hash(**_payload(features={"x": 1.0, "y": 2.0}))
    h2 = compute_feature_hash(**_payload(features={"y": 2.0, "x": 1.0}))
    assert h1 == h2


def test_feature_hash_rejects_nan_features():
    with pytest.raises(CanonicalizationError):
        compute_feature_hash(**_payload(features={"a": float("nan")}))
    with pytest.raises(CanonicalizationError):
        compute_feature_hash(**_payload(features={"g": {"deep": [float("inf")]}}))


def test_demo_detection_hash_regression(config):
    # The checked-in model/embedding fixtures are keyed on this hash; if a
    # canonicalization change breaks it, every fixture lookup fails loudly.
    det = load_det("det_demo")
    assert (
        compute_feature_hash(
            detection_id=det.detection_id,
            features=det.features,
            model_versions=config.model_versions.to_dict(),
            schema_version=config.schema_version,
            numeric_rule_version=config.numeric_rule_version,
        )
        == DEMO_FEATURE_HASH
    )