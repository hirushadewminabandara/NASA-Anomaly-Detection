"""Strict config loading and validation (task R14, AC6).

Every threshold, version and path lives in the YAML; an invalid config
raises ConfigValidationError listing every problem at once. There is no
silent default after config failure (the CLI maps that to exit 2).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from anomaly.config import PRIORITY_INPUT_FIELDS, AnomalyConfig, ConfigValidationError

from conftest import CONFIG_PATH, POLICIES, SERVICE_DIR


def _base_raw() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# the production example config loads and carries the documented values
# ---------------------------------------------------------------------------


def test_example_config_loads_with_documented_values(config):
    assert config.calibration_alpha == 0.05
    assert config.top_k == 3
    assert config.seed == 20261215
    assert config.density_threshold == 0.60
    assert config.known_probability_min == 0.995
    assert config.anomaly_min == 0.50
    assert config.required_feature_groups == ("cutout", "photometry", "lightcurve")
    assert set(config.feature_bounds) == {
        "combined_snr",
        "sharpness",
        "fwhm_arcsec",
        "amplitude",
    }
    assert config.model_versions.to_dict() == {
        "real_bogus": "realbogus-v0.1.0-fixture",
        "anomaly": "anomaly-isoforest-500x128-v0.1.0-fixture",
        "ood": "ood-v0.1.0-fixture",
    }
    assert config.score_semantics_version == "astra-score-semantics-v0.1.0"
    assert config.priority_input_defaults.to_dict() == {name: 0.5 for name in PRIORITY_INPUT_FIELDS}


def test_config_hash_is_deterministic_64_hex(config):
    again = AnomalyConfig.from_yaml(CONFIG_PATH)
    assert config.config_hash == again.config_hash
    assert len(config.config_hash) == 64
    int(config.config_hash, 16)


def test_fixture_paths_resolve_relative_to_config_dir(config):
    assert config.models_dir == (SERVICE_DIR / "tests" / "fixtures" / "models").resolve()
    assert config.calibration_path.parent == config.models_dir
    assert config.embeddings_path == (SERVICE_DIR / "tests" / "fixtures" / "embeddings" / "references.json").resolve()


def test_policy_fixtures_load():
    default = AnomalyConfig.from_yaml(POLICIES / "policy_default.yaml")
    strict = AnomalyConfig.from_yaml(POLICIES / "policy_abstain_strict.yaml")
    assert default.calibration_alpha == 0.05
    assert strict.calibration_alpha == 0.10
    # Strict policy tightens the flag thresholds (config-driven, R14).
    assert strict.density_threshold < default.density_threshold
    assert strict.known_probability_min > default.known_probability_min
    assert strict.anomaly_min > default.anomaly_min
    # Both resolve fixture paths relative to the policies directory.
    assert strict.models_dir == default.models_dir


# ---------------------------------------------------------------------------
# AC6: malformed configs raise ConfigValidationError, never a default
# ---------------------------------------------------------------------------


def test_ac6_empty_model_version_raises():
    raw = _base_raw()
    raw["models"]["real_bogus"] = ""
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    assert "models.real_bogus" in str(excinfo.value)


def test_ac6_alpha_out_of_range_raises():
    for bad in (1.5, -0.1):
        raw = _base_raw()
        raw["calibration"]["alpha"] = bad
        with pytest.raises(ConfigValidationError) as excinfo:
            AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
        assert "calibration.alpha" in str(excinfo.value)


def test_ac6_alpha_non_numeric_raises():
    raw = _base_raw()
    raw["calibration"]["alpha"] = "abc"
    with pytest.raises(ConfigValidationError):
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)


def test_ac6_missing_feature_bounds_raises():
    raw = _base_raw()
    del raw["features"]["feature_bounds"]
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    assert "features.feature_bounds" in str(excinfo.value)


def test_feature_bounds_min_greater_than_max_raises():
    raw = _base_raw()
    raw["features"]["feature_bounds"]["sharpness"] = {"min": 0.9, "max": 0.1}
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    assert "min > max" in str(excinfo.value)


def test_flags_out_of_unit_range_raise():
    raw = _base_raw()
    raw["flags"]["density_threshold"] = 1.5
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    assert "flags.density_threshold" in str(excinfo.value)


def test_priority_input_defaults_out_of_range_raise():
    raw = _base_raw()
    raw["priority_inputs"]["class_utility"] = 2.0
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    assert "priority_inputs.class_utility" in str(excinfo.value)


def test_engine_seed_and_top_k_validated():
    raw = _base_raw()
    raw["engine"]["seed"] = "20261215"
    raw["engine"]["top_k"] = 0
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    message = str(excinfo.value)
    assert "engine.seed" in message
    assert "engine.top_k" in message


def test_all_problems_listed_at_once():
    raw = _base_raw()
    raw["models"]["real_bogus"] = ""
    raw["calibration"]["alpha"] = 1.5
    del raw["features"]["feature_bounds"]
    with pytest.raises(ConfigValidationError) as excinfo:
        AnomalyConfig.from_dict(raw, base_dir=SERVICE_DIR)
    message = str(excinfo.value)
    for key in ("models.real_bogus", "calibration.alpha", "features.feature_bounds"):
        assert key in message


def test_non_mapping_yaml_raises(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("just a string\n", encoding="utf-8")
    with pytest.raises(ConfigValidationError):
        AnomalyConfig.from_yaml(bad)


def test_missing_config_file_raises(tmp_path):
    with pytest.raises(ConfigValidationError):
        AnomalyConfig.from_yaml(tmp_path / "nope.yaml")