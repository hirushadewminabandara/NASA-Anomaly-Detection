"""Config tests (no torch): example config structure + loader behavior."""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest
import yaml

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.yaml"


def test_example_config_parses():
    cfg = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert isinstance(cfg, dict)


def test_example_config_has_required_sections():
    cfg = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    for key in ("seed", "device", "dataset", "model", "training", "calibration", "export"):
        assert key in cfg, f"missing top-level key: {key}"


def test_example_config_types():
    cfg = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert isinstance(cfg["seed"], int)
    assert cfg["device"] in {"auto", "cpu", "cuda", "mps"}
    assert isinstance(cfg["dataset"]["n_real"], int)
    assert isinstance(cfg["model"]["real_bogus"]["num_classes"], int)
    assert 0.0 < cfg["training"]["learning_rate"] < 1.0
    assert 0.0 < cfg["training"]["val_split"] < 1.0


def test_load_config_missing_file_raises():
    main_mod = importlib.import_module("training.__main__")
    with pytest.raises(SystemExit, match="config not found"):
        main_mod._load_config("does_not_exist.yaml")


def test_load_config_example_roundtrip():
    main_mod = importlib.import_module("training.__main__")
    cfg = main_mod._load_config(str(EXAMPLE))
    assert cfg["seed"] == yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))["seed"]