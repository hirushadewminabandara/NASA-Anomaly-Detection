"""Fixture-backed P(real) adapter (task R2, AC1).

Fixture lookup by feature_hash returns the expected score; a missing
fixture raises the documented deployment error (FixtureModelNotFound);
an invalid fixture raises FixtureInvalidError; the adapter reports the
fixture's OWN model_version so MODEL_MISMATCH can fire (R6).
"""

from __future__ import annotations

import json

import pytest

from anomaly.adapters import FixtureInvalidError, FixtureModelNotFound, FixtureRealBogusModel

from conftest import DEMO_FEATURE_HASH, MODELS, write_model_fixture  # noqa: F401 (fixture)


def test_fixture_lookup_returns_expected_score():
    result = FixtureRealBogusModel(MODELS, DEMO_FEATURE_HASH).score({})
    assert result.score == pytest.approx(0.97)
    assert result.uncertainty == pytest.approx(0.02)
    assert result.model_version == "realbogus-v0.1.0-fixture"
    assert result.feature_hash == DEMO_FEATURE_HASH


def test_missing_fixture_raises_documented_error(tmp_path):
    model = FixtureRealBogusModel(tmp_path, "0" * 64)
    with pytest.raises(FixtureModelNotFound) as excinfo:
        model.score({})
    assert "no realbogus fixture" in str(excinfo.value)


def test_invalid_fixture_rejected(tmp_path):
    # score out of range
    write_model_fixture(tmp_path, "realbogus", "a" * 64, 1.5, 0.1, "v1")
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "a" * 64).score({})
    # negative uncertainty
    write_model_fixture(tmp_path, "realbogus", "b" * 64, 0.5, -0.1, "v1")
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "b" * 64).score({})
    # empty model_version
    write_model_fixture(tmp_path, "realbogus", "c" * 64, 0.5, 0.1, "")
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "c" * 64).score({})
    # malformed JSON
    (tmp_path / f"realbogus_{'d' * 64}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "d" * 64).score({})


def test_adapter_reports_fixture_version_not_pinned(tmp_path):
    # The fixture's own version string must survive: if it differs from
    # the config-pinned one, the engine's MODEL_MISMATCH check fires.
    write_model_fixture(tmp_path, "realbogus", "e" * 64, 0.5, 0.1, "rogue-v9.9.9")
    result = FixtureRealBogusModel(tmp_path, "e" * 64).score({})
    assert result.model_version == "rogue-v9.9.9"


def test_bad_feature_hash_format_rejected(tmp_path):
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "not-a-hash").score({})
    with pytest.raises(FixtureInvalidError):
        FixtureRealBogusModel(tmp_path, "A" * 64).score({})  # uppercase hex