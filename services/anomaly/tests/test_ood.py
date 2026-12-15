"""Fixture-backed OOD adapter (task R2, AC1)."""

from __future__ import annotations

import pytest

from anomaly.adapters import FixtureInvalidError, FixtureModelNotFound, FixtureOODModel
from anomaly.models import OODResult

from conftest import DEMO_FEATURE_HASH, MODELS, write_model_fixture  # noqa: F401 (fixture)


def test_fixture_lookup_returns_expected_score():
    result = FixtureOODModel(MODELS, DEMO_FEATURE_HASH).score({})
    assert result.score == pytest.approx(0.12)
    assert result.uncertainty == pytest.approx(0.03)
    assert result.model_version == "ood-v0.1.0-fixture"
    assert result.feature_hash == DEMO_FEATURE_HASH


def test_missing_fixture_raises_documented_error(tmp_path):
    with pytest.raises(FixtureModelNotFound) as excinfo:
        FixtureOODModel(tmp_path, "0" * 64).score({})
    assert "no ood fixture" in str(excinfo.value)


def test_invalid_fixture_rejected(tmp_path):
    write_model_fixture(tmp_path, "ood", "a" * 64, 0.5, float("nan"), "v1")
    with pytest.raises(FixtureInvalidError):
        FixtureOODModel(tmp_path, "a" * 64).score({})


def test_result_type_is_ood_result():
    result = FixtureOODModel(MODELS, DEMO_FEATURE_HASH).score({})
    assert isinstance(result, OODResult)