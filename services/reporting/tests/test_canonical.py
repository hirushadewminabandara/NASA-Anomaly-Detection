"""Appendix B.3 canonical-JSON tests (R2): 12 sig digits half-even, sorted
keys, UTF-8 NFC, array order preserved, NaN/Inf invalid, reproducibility."""

from __future__ import annotations

import json

import pytest

from reporting.build_report import build_report, finalize_package
from reporting.canonical import (
    CanonicalizationError,
    canonical_float,
    canonical_json,
    canonical_sha256,
)


def test_twelve_significant_digits():
    # 0.123111111111|1111 -> 12 sig digits TRUNCATES (13th digit is 1):
    assert canonical_json(0.12311111111111111) == "0.123111111111"
    # 0.1234567890129 -> 12 sig digits ROUNDS UP (13th digit is 9):
    assert canonical_json(0.1234567890129) == "0.123456789013"
    # Canonical floats are FIXED-POINT (format(d, "f")) - no exponent form.
    assert canonical_json(1.234567890123456e-15) == "0.00000000000000123456789012"


def test_half_even_rounding():
    # 13th digit is 5 exactly: round the 12th to EVEN.
    assert canonical_json(0.5001111111105) == "0.500111111110"   # 0 stays (even)
    assert canonical_json(0.5001111111115) == "0.500111111112"   # 1 -> 2 (even)


def test_negative_zero_normalizes():
    assert canonical_json(-0.0) == "0.0"
    assert canonical_json({"z": -0.0}) == '{"z":0.0}'


def test_nan_inf_raise():
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(CanonicalizationError, match="NaN/Infinity"):
            canonical_json(bad)
        with pytest.raises(CanonicalizationError):
            canonical_json([bad])


def test_keys_sorted():
    assert canonical_json({"b": 1, "a": 2, "C": 3}) == '{"C":3,"a":2,"b":1}'


def test_array_order_preserved():
    assert canonical_json([3, 1, 2]) == "[3,1,2]"
    assert canonical_json({"k": [3, 1, 2]}) == '{"k":[3,1,2]}'


def test_strings_nfc():
    # e + combining acute -> precomposed e-acute
    assert canonical_json("e\u0301") == '"\u00e9"'


def test_compact_separators():
    assert canonical_json({"a": [1, 2], "b": None}) == '{"a":[1,2],"b":null}'


def test_non_json_types_raise():
    with pytest.raises(CanonicalizationError, match="non-JSON type"):
        canonical_json({1, 2, 3})
    with pytest.raises(CanonicalizationError):
        canonical_json(object())
    with pytest.raises(CanonicalizationError, match="keys must be strings"):
        canonical_json({1: "x"})


def test_scalars():
    assert canonical_json(None) == "null"
    assert canonical_json(True) == "true"
    assert canonical_json(False) == "false"
    assert canonical_json(42) == "42"
    assert canonical_json(-7) == "-7"


def test_sha256_deterministic_and_order_insensitive():
    a = {"x": 1, "y": [1, 2]}
    b = {"y": [1, 2], "x": 1}
    assert canonical_sha256(a) == canonical_sha256(b)
    assert len(canonical_sha256(a)) == 64
    assert canonical_sha256(a) == canonical_sha256(a)


def test_canonical_float_round_trip_stable():
    v = canonical_float(0.1234567890129)
    assert v == 0.123456789013
    # A canonical-precision float re-serializes to the same canonical bytes.
    assert canonical_json(v) == canonical_json(0.123456789013)


def test_package_sha256_reproducible(config, transient_candidate):
    r1 = build_report(transient_candidate, config)
    r2 = build_report(transient_candidate, config)
    finalize_package(r1)
    finalize_package(r2)
    assert r1.package_sha256 == r2.package_sha256
    # Any field change -> different hash.
    r2.recommended_followup.append("changed")
    assert r2.package_sha256_value() != r1.package_sha256