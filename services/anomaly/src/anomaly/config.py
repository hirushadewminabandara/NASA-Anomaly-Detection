"""Configuration loading and validation (task R14, AC6).

Every threshold, version and fixture path lives in the YAML config -
nothing is hardcoded outside it (R14). Validation is strict: an invalid
config raises ConfigValidationError listing every problem at once; the
CLI converts that into exit code 2 with a stderr message and no silent
defaults (no silent threshold default after config failure).

AC6 guarantees: empty model_version, calibration_alpha outside [0, 1],
and missing feature_bounds each raise ConfigValidationError.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from anomaly.feature_hash import canonical_sha256
from anomaly.models import ModelVersions, PriorityInputsBlock


class ConfigValidationError(ValueError):
    """Raised for any invalid configuration (documented error; CLI exits 2)."""


PRIORITY_INPUT_FIELDS = ("class_utility", "rarity", "urgency", "feasibility", "evidence_quality")


@dataclass(frozen=True)
class AnomalyConfig:
    """Validated runtime configuration plus the raw document and its hash."""

    model_versions: ModelVersions
    calibration_alpha: float
    feature_bounds: dict[str, tuple[float, float]]
    required_feature_groups: tuple[str, ...]
    density_threshold: float
    known_probability_min: float
    anomaly_min: float
    priority_input_defaults: PriorityInputsBlock
    seed: int
    score_semantics_version: str
    numeric_rule_version: str
    schema_version: str
    top_k: int
    models_dir: Path
    calibration_path: Path
    embeddings_path: Path
    raw: dict[str, Any]
    config_hash: str

    @classmethod
    def from_yaml(cls, path: str | Path) -> "AnomalyConfig":
        path = Path(path)
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigValidationError(f"{path}: invalid YAML: {exc}") from exc
        except OSError as exc:
            raise ConfigValidationError(f"{path}: cannot read config: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigValidationError(f"{path}: config must be a mapping")
        return cls.from_dict(raw, base_dir=path.parent)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], base_dir: Path | None = None) -> "AnomalyConfig":
        errors: list[str] = []

        # --- models: one versioned model per task (spec section 3) ---
        models_raw = raw.get("models")
        versions: dict[str, str] = {}
        if not isinstance(models_raw, dict):
            errors.append("models: missing section (must be a mapping)")
        else:
            for name in ("real_bogus", "anomaly", "ood"):
                value = models_raw.get(name)
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"models.{name}: must be a non-empty string")
                else:
                    versions[name] = value.strip()
        model_versions = (
            ModelVersions(**versions) if len(versions) == 3 else ModelVersions("", "", "")
        )

        # --- calibration: split-conformal alpha in [0, 1] ---
        cal_raw = raw.get("calibration")
        alpha: float | None = None
        if not isinstance(cal_raw, dict):
            errors.append("calibration: missing section (must be a mapping)")
        else:
            alpha = cal_raw.get("alpha")
            if not isinstance(alpha, (int, float)) or isinstance(alpha, bool):
                errors.append("calibration.alpha: must be a number")
                alpha = None
            else:
                alpha = float(alpha)
                if not (0.0 <= alpha <= 1.0):
                    errors.append(f"calibration.alpha: must be within [0, 1], got {alpha}")
                    alpha = None

        # --- features: bounds required, groups required ---
        feat_raw = raw.get("features")
        feature_bounds: dict[str, tuple[float, float]] = {}
        required_groups: tuple[str, ...] = ()
        if not isinstance(feat_raw, dict):
            errors.append("features: missing section (must be a mapping)")
        else:
            bounds_raw = feat_raw.get("feature_bounds")
            if not isinstance(bounds_raw, dict) or not bounds_raw:
                errors.append(
                    "features.feature_bounds: missing or empty (required; every "
                    "checked feature needs an explicit [min, max] range)"
                )
            else:
                for fname, bounds in bounds_raw.items():
                    if not isinstance(bounds, dict) or "min" not in bounds or "max" not in bounds:
                        errors.append(f"features.feature_bounds.{fname}: must have min and max")
                        continue
                    lo, hi = bounds["min"], bounds["max"]
                    if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
                        errors.append(f"features.feature_bounds.{fname}: min/max must be numbers")
                        continue
                    if float(lo) > float(hi):
                        errors.append(f"features.feature_bounds.{fname}: min > max")
                        continue
                    feature_bounds[str(fname)] = (float(lo), float(hi))
            groups = feat_raw.get("required_feature_groups")
            if not isinstance(groups, list) or not groups or not all(
                isinstance(g, str) and g for g in groups
            ):
                errors.append(
                    "features.required_feature_groups: must be a non-empty list of strings"
                )
            else:
                required_groups = tuple(groups)

        # --- flags: crowded-field density + known-but-anomalous thresholds ---
        flags_raw = raw.get("flags")
        density_threshold: float | None = None
        known_min: float | None = None
        anomaly_min: float | None = None
        if not isinstance(flags_raw, dict):
            errors.append("flags: missing section (must be a mapping)")
        else:
            for key in ("density_threshold", "known_probability_min", "anomaly_min"):
                value = flags_raw.get(key)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    errors.append(f"flags.{key}: must be a number")
                elif not (0.0 <= float(value) <= 1.0):
                    errors.append(f"flags.{key}: must be within [0, 1], got {value}")
                else:
                    float(value)
            density_threshold = _unit_or_none(flags_raw.get("density_threshold"), errors, "flags.density_threshold")
            known_min = _unit_or_none(flags_raw.get("known_probability_min"), errors, "flags.known_probability_min")
            anomaly_min = _unit_or_none(flags_raw.get("anomaly_min"), errors, "flags.anomaly_min")

        # --- priority inputs: documented scaffold defaults (R9) ---
        prio_raw = raw.get("priority_inputs")
        defaults: dict[str, float] = {}
        if not isinstance(prio_raw, dict):
            errors.append("priority_inputs: missing section (must be a mapping)")
        else:
            for name in PRIORITY_INPUT_FIELDS:
                value = prio_raw.get(name)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    errors.append(f"priority_inputs.{name}: must be a number")
                elif not (0.0 <= float(value) <= 1.0):
                    errors.append(f"priority_inputs.{name}: must be within [0, 1], got {value}")
                else:
                    defaults[name] = float(value)
        priority_input_defaults = (
            PriorityInputsBlock(**defaults) if len(defaults) == 5 else PriorityInputsBlock(0, 0, 0, 0, 0)
        )

        # --- engine: seed, versions, embedding neighborhood size ---
        engine_raw = raw.get("engine")
        seed: int | None = None
        score_semantics_version: str | None = None
        numeric_rule_version: str | None = None
        schema_version: str | None = None
        top_k: int | None = None
        if not isinstance(engine_raw, dict):
            errors.append("engine: missing section (must be a mapping)")
        else:
            seed = engine_raw.get("seed")
            if not isinstance(seed, int) or isinstance(seed, bool):
                errors.append("engine.seed: must be an integer")
                seed = None
            for key in ("score_semantics_version", "numeric_rule_version", "schema_version"):
                value = engine_raw.get(key)
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"engine.{key}: must be a non-empty string")
            score_semantics_version = _nonempty(engine_raw.get("score_semantics_version"))
            numeric_rule_version = _nonempty(engine_raw.get("numeric_rule_version"))
            schema_version = _nonempty(engine_raw.get("schema_version"))
            top_k = engine_raw.get("top_k")
            if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
                errors.append("engine.top_k: must be an integer >= 1")
                top_k = None

        # --- fixture locations (task SCOPE: fixtures only, no catalogs) ---
        fixtures_raw = raw.get("fixtures")
        models_dir = calibration_path = embeddings_path = None
        if not isinstance(fixtures_raw, dict):
            errors.append("fixtures: missing section (must be a mapping)")
        else:
            for key in ("models_dir", "calibration_path", "embeddings_path"):
                value = fixtures_raw.get(key)
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"fixtures.{key}: must be a non-empty path string")
                else:
                    value.strip()
            p = lambda key: _resolve(fixtures_raw.get(key), base_dir)  # noqa: E731
            models_dir = p("models_dir")
            calibration_path = p("calibration_path")
            embeddings_path = p("embeddings_path")

        if errors:
            raise ConfigValidationError(
                "invalid configuration:\n- " + "\n- ".join(dict.fromkeys(errors))
            )

        assert isinstance(model_versions.real_bogus, str) and model_versions.real_bogus
        assert alpha is not None
        assert density_threshold is not None and known_min is not None and anomaly_min is not None
        assert isinstance(seed, int) and isinstance(top_k, int)
        assert score_semantics_version and numeric_rule_version and schema_version
        assert isinstance(models_dir, Path) and isinstance(calibration_path, Path)
        assert isinstance(embeddings_path, Path)

        return cls(
            model_versions=model_versions,
            calibration_alpha=alpha,
            feature_bounds=feature_bounds,
            required_feature_groups=required_groups,
            density_threshold=density_threshold,
            known_probability_min=known_min,
            anomaly_min=anomaly_min,
            priority_input_defaults=priority_input_defaults,
            seed=seed,
            score_semantics_version=score_semantics_version,
            numeric_rule_version=numeric_rule_version,
            schema_version=schema_version,
            top_k=top_k,
            models_dir=models_dir,
            calibration_path=calibration_path,
            embeddings_path=embeddings_path,
            raw=raw,
            config_hash=canonical_sha256(raw),
        )


def _unit_or_none(value: Any, errors: list[str], name: str) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= float(value) <= 1.0:
        return float(value)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        errors.append(f"{name}: must be a number")
    return None


def _nonempty(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _resolve(value: Any, base_dir: Path | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value.strip())
    if base_dir is not None and not path.is_absolute():
        path = (base_dir / path).resolve()
    return path