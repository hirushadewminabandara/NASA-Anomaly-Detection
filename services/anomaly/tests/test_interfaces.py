"""Model protocols and adapter conformance (task R1, AC1).

Each protocol must be importable, runtime-checkable and declare the
``score`` method; each fixture adapter must satisfy its protocol and
return the documented result structure.
"""

from __future__ import annotations

import inspect

import pytest

from anomaly.adapters import FixtureAnomalyModel, FixtureOODModel, FixtureRealBogusModel
from anomaly.interfaces import AnomalyModel, OODModel, RealBogusModel
from anomaly.models import AnomalyResult, OODResult, RealBogusResult

from conftest import DEMO_FEATURE_HASH, MODELS, config  # noqa: F401 (fixture)


# ---------------------------------------------------------------------------
# protocols: importable, runtime-checkable, required method present
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("protocol", [RealBogusModel, AnomalyModel, OODModel])
def test_protocol_importable_with_score_method(protocol):
    assert inspect.isclass(protocol)
    assert hasattr(protocol, "score")
    # runtime_checkable: isinstance works on structural conformance.
    assert getattr(protocol, "_is_runtime_protocol", False) is True


def test_protocols_declare_score_signature():
    for protocol in (RealBogusModel, AnomalyModel, OODModel):
        sig = inspect.signature(protocol.score)
        params = list(sig.parameters)
        assert "self" in params
        assert "features" in params


# ---------------------------------------------------------------------------
# adapters satisfy their protocols and return the documented structure
# ---------------------------------------------------------------------------


def test_fixture_realbogus_implements_protocol():
    model = FixtureRealBogusModel(MODELS, DEMO_FEATURE_HASH)
    assert isinstance(model, RealBogusModel)
    result = model.score({})
    assert isinstance(result, RealBogusResult)
    assert result.feature_hash == DEMO_FEATURE_HASH
    assert 0.0 <= result.score <= 1.0
    assert result.uncertainty >= 0.0
    assert result.model_version


def test_fixture_anomaly_implements_protocol():
    model = FixtureAnomalyModel(MODELS, DEMO_FEATURE_HASH)
    assert isinstance(model, AnomalyModel)
    result = model.score({})
    assert isinstance(result, AnomalyResult)
    assert result.feature_hash == DEMO_FEATURE_HASH


def test_fixture_ood_implements_protocol():
    model = FixtureOODModel(MODELS, DEMO_FEATURE_HASH)
    assert isinstance(model, OODModel)
    result = model.score({})
    assert isinstance(result, OODResult)
    assert result.feature_hash == DEMO_FEATURE_HASH


def test_result_structures_carry_required_fields():
    # R1: score (0-1), uncertainty, model_version, feature_hash.
    for result in (
        FixtureRealBogusModel(MODELS, DEMO_FEATURE_HASH).score({}),
        FixtureAnomalyModel(MODELS, DEMO_FEATURE_HASH).score({}),
        FixtureOODModel(MODELS, DEMO_FEATURE_HASH).score({}),
    ):
        assert isinstance(result.score, float)
        assert isinstance(result.uncertainty, float)
        assert isinstance(result.model_version, str) and result.model_version
        assert isinstance(result.feature_hash, str) and len(result.feature_hash) == 64


def test_non_conforming_object_fails_protocol_check():
    class NotAModel:
        pass

    assert not isinstance(NotAModel(), RealBogusModel)
    assert not isinstance(NotAModel(), AnomalyModel)
    assert not isinstance(NotAModel(), OODModel)