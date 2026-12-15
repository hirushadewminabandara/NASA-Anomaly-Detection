"""CLI contract (task R12, AC2, AC3): exit codes 0 / 1 / 2 and valid
JSON on stdout.

- 0: scored, INCLUDING a legitimate abstained result (valid output).
- 2: invalid configuration (stderr message; no silent defaults).
- 1: detection fixture load error or fixture deployment error.
"""

from __future__ import annotations

import json

import pytest

from anomaly.__main__ import main

from conftest import CONFIG_PATH, DETECTIONS, POLICIES  # noqa: F401 (fixture)


def _run(argv, capsys):
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured


def test_cli_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--config" in out
    assert "--detection" in out


def test_cli_scores_clean_detection_and_emits_valid_json(capsys):
    code, captured = _run(
        ["--config", str(CONFIG_PATH), "--detection", str(DETECTIONS / "detection_clean_high_anomaly.json")],
        capsys,
    )
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["detection_id"] == "detection-clean-high-anomaly"
    assert payload["abstained"] is False
    assert payload["scores"]["real_probability"] == pytest.approx(0.96)
    assert payload["scores"]["anomaly_score"] == pytest.approx(0.87)
    assert payload["scores"]["ood_score"] == pytest.approx(0.10)
    assert payload["scores"]["score_semantics_version"] == "astra-score-semantics-v0.1.0"
    assert "priority" not in payload["scores"]
    assert payload["conformal_set"] == ["REAL"]
    assert payload["known_but_anomalous"] is False
    assert payload["crowded_field_ambiguity"] is False
    assert payload["priority_input_source"] == "config"
    assert len(payload["feature_hash"]) == 64
    assert payload["config_hash"] is not None


def test_cli_pretty_flag(capsys):
    code, captured = _run(
        ["--config", str(CONFIG_PATH), "--detection", str(DETECTIONS / "det_demo.json"), "--pretty"],
        capsys,
    )
    assert code == 0
    assert "\n  " in captured.out  # indented
    json.loads(captured.out)  # still valid JSON


def test_cli_abstained_result_is_valid_output_exit_zero(capsys):
    code, captured = _run(
        ["--config", str(CONFIG_PATH), "--detection", str(DETECTIONS / "det_corrupt.json")],
        capsys,
    )
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["abstained"] is True
    assert payload["abstain_reason"] == "CORRUPT_TENSOR"
    assert payload["model_versions"] is not None
    assert payload["feature_hash"] is None


def test_cli_invalid_config_exits_two(capsys, tmp_path):
    bad = tmp_path / "bad_config.yaml"
    bad.write_text("models:\n  real_bogus: \"\"\n", encoding="utf-8")
    code, captured = _run(["--config", str(bad), "--detection", str(DETECTIONS / "det_demo.json")], capsys)
    assert code == 2
    assert "config error" in captured.err
    assert captured.out == ""


def test_cli_missing_detection_fixture_exits_one(capsys, tmp_path):
    code, captured = _run(
        ["--config", str(CONFIG_PATH), "--detection", str(tmp_path / "nope.json")],
        capsys,
    )
    assert code == 1
    assert "DetectionLoadError" in captured.err
    assert captured.out == ""


def test_cli_missing_model_fixture_exits_one(capsys, tmp_path):
    # A config whose models_dir points at an empty directory: the
    # detection loads, but the model fixture deployment is broken ->
    # exit 1, never a silent score.
    import shutil

    from conftest import MODELS

    empty_models = tmp_path / "models"
    empty_models.mkdir()
    shutil.copyfile(MODELS / "conformal_calibration.json", tmp_path / "calibration.json")
    config_text = (CONFIG_PATH.read_text(encoding="utf-8"))
    config_text = config_text.replace('models_dir: "tests/fixtures/models"', f'models_dir: "{empty_models.as_posix()}"')
    config_text = config_text.replace(
        'calibration_path: "tests/fixtures/models/conformal_calibration.json"',
        f'calibration_path: "{(tmp_path / "calibration.json").as_posix()}"',
    )
    config_text = config_text.replace(
        'embeddings_path: "tests/fixtures/embeddings/references.json"',
        f'embeddings_path: "{(MODELS.parent / "embeddings" / "references.json").as_posix()}"',
    )
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(config_text, encoding="utf-8")
    code, captured = _run(["--config", str(cfg_path), "--detection", str(DETECTIONS / "det_demo.json")], capsys)
    assert code == 1
    assert "FixtureModelNotFound" in captured.err


def test_cli_policy_fixture_runs(capsys):
    code, captured = _run(
        ["--config", str(POLICIES / "policy_default.yaml"), "--detection", str(DETECTIONS / "detection_clean_high_anomaly.json")],
        capsys,
    )
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["abstained"] is False