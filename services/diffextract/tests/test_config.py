"""Config validation (AC6 / R14): invalid config raises, no silent defaults."""

from __future__ import annotations

import copy

import pytest
import yaml

from diffextract.config import ConfigValidationError, DiffExtractConfig

from conftest import CONFIG_PATH


def _raw() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def test_example_config_loads(config):
    assert len(config.config_hash) == 64
    int(config.config_hash, 16)  # valid hex
    assert config.engine.difference_sign == "science_minus_reference"
    assert config.detection.snr_threshold == 5.0
    assert config.healpix.nside == 64
    assert config.healpix.ordering == "ring"


def test_config_hash_deterministic():
    a = DiffExtractConfig.from_yaml(CONFIG_PATH)
    b = DiffExtractConfig.from_yaml(CONFIG_PATH)
    assert a.config_hash == b.config_hash


def test_from_yaml_rejects_non_mapping(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ConfigValidationError, match="mapping"):
        DiffExtractConfig.from_yaml(p)


def test_from_dict_rejects_non_mapping():
    with pytest.raises(ConfigValidationError, match="mapping"):
        DiffExtractConfig.from_dict([1, 2, 3])


def test_missing_section_raises():
    raw = _raw()
    del raw["identity"]
    with pytest.raises(ConfigValidationError, match="identity"):
        DiffExtractConfig.from_dict(raw)


def test_invalid_snr_threshold_zero_raises():
    raw = _raw()
    raw["detection"]["snr_threshold"] = 0
    with pytest.raises(ConfigValidationError, match="snr_threshold"):
        DiffExtractConfig.from_dict(raw)


def test_negative_snr_threshold_raises():
    raw = _raw()
    raw["detection"]["snr_threshold"] = -1.0
    with pytest.raises(ConfigValidationError, match="snr_threshold"):
        DiffExtractConfig.from_dict(raw)


def test_wrong_difference_sign_raises():
    raw = _raw()
    raw["engine"]["difference_sign"] = "reference_minus_science"
    with pytest.raises(ConfigValidationError, match="science_minus_reference"):
        DiffExtractConfig.from_dict(raw)


def test_invalid_namespace_uuid_raises():
    raw = _raw()
    raw["identity"]["namespace_uuid"] = "not-a-uuid"
    with pytest.raises(ConfigValidationError, match="namespace_uuid"):
        DiffExtractConfig.from_dict(raw)


def test_invalid_status_policy_raises():
    raw = _raw()
    raw["quality"]["status_policy"]["saturated"] = "EXPLODED"
    with pytest.raises(ConfigValidationError, match="status_policy"):
        DiffExtractConfig.from_dict(raw)


def test_invalid_healpix_ordering_raises():
    raw = _raw()
    raw["healpix"]["ordering"] = "zebra"
    with pytest.raises(ConfigValidationError, match="ordering"):
        DiffExtractConfig.from_dict(raw)


def test_small_aperture_outside_radii_raises():
    raw = _raw()
    raw["photometry"]["small_aperture_pix"] = 2.5  # radii are 2..6 integers
    with pytest.raises(ConfigValidationError, match="small_aperture_pix"):
        DiffExtractConfig.from_dict(raw)


def test_errors_accumulate():
    raw = _raw()
    raw["detection"]["snr_threshold"] = 0
    raw["engine"]["difference_sign"] = "wrong"
    raw["healpix"]["ordering"] = "zebra"
    with pytest.raises(ConfigValidationError) as ei:
        DiffExtractConfig.from_dict(raw)
    msg = str(ei.value)
    assert "snr_threshold" in msg
    assert "science_minus_reference" in msg
    assert "ordering" in msg


def test_pinned_namespace_is_documented_default():
    # R8: the scaffold namespace is pinned in config because parent
    # section 4.1 does not define one (TODO gap).
    cfg = DiffExtractConfig.from_yaml(CONFIG_PATH)
    assert cfg.identity.namespace_uuid == "d01023d8-8e95-51d2-9ded-a12ec1a6785e"
