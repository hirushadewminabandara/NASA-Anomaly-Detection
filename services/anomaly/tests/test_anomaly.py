"""Fixture-backed anomaly adapter (task R2, AC1).

Same contract as the real/bogus adapter, plus the R11 naming rule: the
output field is ``score`` on an AnomalyResult consumed as anomaly_score
- never "anomaly_probability".
"""

from __future__ import annotations

import pytest

from anomaly.adapters import FixtureAnomalyModel, FixtureInvalidError, FixtureModelNotFound
from anomaly.models import AnomalyResult

from conftest import DEMO_FEATURE_HASH, MODELS, write_model_fixture  # noqa: F401 (fixture)


def test_fixture_lookup_returns_expected_score():
    result = FixtureAnomalyModel(MODELS, DEMO_FEATURE_HASH).score({})
    assert result.score == pytest.approx(0.88)
    assert result.uncertainty == pytest.approx(0.05)
    assert result.model_version == "anomaly-isoforest-500x128-v0.1.0-fixture"
    assert result.feature_hash == DEMO_FEATURE_HASH


def test_missing_fixture_raises_documented_error(tmp_path):
    with pytest.raises(FixtureModelNotFound) as excinfo:
        FixtureAnomalyModel(tmp_path, "0" * 64).score({})
    assert "no anomaly fixture" in str(excinfo.value)


def test_invalid_fixture_rejected(tmp_path):
    write_model_fixture(tmp_path, "anomaly", "a" * 64, -0.2, 0.1, "v1")
    with pytest.raises(FixtureInvalidError):
        FixtureAnomalyModel(tmp_path, "a" * 64).score({})


def test_score_is_ranking_only_not_a_probability():
    # R11: the result type carries no probability-named field; the
    # anomaly output is a score in [0, 1] consumed as anomaly_score.
    result = FixtureAnomalyModel(MODELS, DEMO_FEATURE_HASH).score({})
    assert isinstance(result, AnomalyResult)
    assert not any("probability" in name for name in vars(result))
    assert 0.0 <= result.score <= 1.0