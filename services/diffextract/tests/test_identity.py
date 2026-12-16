"""Identity, provenance hashing and canonical JSON (R8, sections 4.1/4.3)."""

from __future__ import annotations

import hashlib
import uuid

import numpy as np
import pytest

from diffextract.identity import (
    CanonicalizationError,
    canonical_json,
    canonical_sha256,
    detection_id,
    event_id,
    input_sha256,
    native_detection_id,
    run_id,
    science_sha256,
)

NS = "d01023d8-8e95-51d2-9ded-a12ec1a6785e"  # pinned scaffold namespace (R8)
BASE = dict(
    namespace_uuid=NS,
    source_id="diffextract-scaffold",
    source_product_id="roman-sim-wfi-f158-v0",
    native_detection_id="diffextract-exp_001-00000",
    normalization_version="diffextract-v1",
)


# ---------------------------------------------------------------- native id
def test_native_detection_id_deterministic():
    a = native_detection_id("exp_001", 0)
    b = native_detection_id("exp_001", 0)
    assert a == b == "diffextract-exp_001-00000"


def test_native_detection_id_index_format():
    assert native_detection_id("e", 7) == "diffextract-e-00007"
    assert native_detection_id("e", 12345) == "diffextract-e-12345"


def test_native_detection_id_validation():
    with pytest.raises(ValueError):
        native_detection_id("", 0)
    with pytest.raises(ValueError):
        native_detection_id("e", -1)


# ---------------------------------------------------------------- detection_id
def test_detection_id_deterministic():
    assert detection_id(**BASE) == detection_id(**BASE)


def test_detection_id_is_valid_v5_uuid():
    u = uuid.UUID(detection_id(**BASE))
    assert u.version == 5


def test_detection_id_matches_independent_uuid5():
    # Reproduce section 4.1 literally: UUIDv5 over the concatenation.
    expected = str(uuid.uuid5(uuid.UUID(NS), BASE["source_id"] + BASE["source_product_id"]
                              + BASE["native_detection_id"] + BASE["normalization_version"]))
    assert detection_id(**BASE) == expected


def test_detection_id_differs_when_any_input_differs():
    base = detection_id(**BASE)
    for key in ("source_id", "source_product_id", "native_detection_id", "normalization_version"):
        variant = dict(BASE)
        variant[key] = variant[key] + "-x"
        assert detection_id(**variant) != base, key


def test_detection_id_normalization_version_change():
    a = detection_id(**BASE)
    b = detection_id(**{**BASE, "normalization_version": "diffextract-v2"})
    assert a != b


def test_detection_id_namespace_change():
    a = detection_id(**BASE)
    b = detection_id(**{**BASE, "namespace_uuid": str(uuid.uuid4())})
    assert a != b


# ---------------------------------------------------------------- event/run/input ids
def test_event_id_deterministic_and_discriminating():
    kw = dict(namespace_uuid=NS, source_product_id=BASE["source_product_id"],
              native_detection_id=BASE["native_detection_id"], detection_id_value="det-1")
    assert event_id(**kw) == event_id(**kw)
    other = event_id(**{**kw, "native_detection_id": "diffextract-e-00001"})
    assert other != event_id(**kw)


def test_run_id_deterministic_and_discriminating():
    kw = dict(namespace_uuid=NS, config_hash="c" * 64, science_sha256="s" * 64,
              exposure_ids=("exp_001", "exp_002"))
    assert run_id(**kw) == run_id(**kw)
    assert run_id(**{**kw, "config_hash": "d" * 64}) != run_id(**kw)
    assert run_id(**{**kw, "exposure_ids": ("exp_001",)}) != run_id(**kw)


def test_input_sha256_deterministic_and_discriminating():
    kw = dict(config_hash="c" * 64, science_sha="s" * 64, reference_sha="r" * 64,
              exposure_id="exp_001")
    assert input_sha256(**kw) == input_sha256(**kw)
    assert input_sha256(**{**kw, "reference_sha": None}) != input_sha256(**kw)
    assert len(input_sha256(**kw)) == 64


def test_science_sha256_deterministic_and_discriminating():
    a = np.arange(12, dtype=float).reshape(3, 4)
    assert science_sha256(a) == science_sha256(a.copy())
    b = a + 1.0
    assert science_sha256(b) != science_sha256(a)


# ---------------------------------------------------------------- canonical JSON
def test_canonical_json_key_order():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_canonical_json_array_order_preserved():
    assert canonical_json([3, 1, 2]) == "[3,1,2]"


def test_canonical_json_bool_before_int():
    assert canonical_json(True) == "true"
    assert canonical_json(False) == "false"
    assert canonical_json(1) == "1"
    assert canonical_json(None) == "null"


def test_canonical_json_float_12_sig_digits():
    # 0.123456789012345 (15 sig digits) -> 12 sig digits, 13th digit 3 rounds down
    assert canonical_json({"x": 0.123456789012345}) == '{"x":0.123456789012}'


def test_canonical_json_round_half_even():
    # exact half at the 13th digit: 0.123456789012|5 -> last kept digit 2 is
    # even -> rounds down
    assert canonical_json({"x": 0.1234567890125}) == '{"x":0.123456789012}'


def test_canonical_json_negative_zero():
    assert canonical_json({"z": -0.0}) == '{"z":0.0}'


def test_canonical_json_nan_raises():
    with pytest.raises(CanonicalizationError):
        canonical_json({"x": float("nan")})
    with pytest.raises(CanonicalizationError):
        canonical_json([float("inf")])


def test_canonical_json_non_string_key_raises():
    with pytest.raises(CanonicalizationError):
        canonical_json({1: "x"})


def test_canonical_json_non_json_type_raises():
    with pytest.raises(CanonicalizationError):
        canonical_json({"x": {1, 2, 3}})  # set is not JSON


def test_canonical_sha256_matches_manual():
    payload = {"b": 1, "a": [1.0, 2]}
    expected = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    assert canonical_sha256(payload) == expected
