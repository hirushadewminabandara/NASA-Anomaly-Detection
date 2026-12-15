"""Shared fixtures and helpers for the anomaly service test suite.

Paths are anchored to the service directory so the suite runs from any
working directory. The session-scoped ``config`` fixture loads
config.example.yaml through the real loader - every test exercises the
production configuration path, not a test-only shortcut.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from anomaly.config import AnomalyConfig
from anomaly.feature_hash import compute_feature_hash
from anomaly.models import DetectionInput, load_detection

SERVICE_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = SERVICE_DIR / "config.example.yaml"
DETECTIONS = SERVICE_DIR / "tests" / "fixtures" / "detections"
MODELS = SERVICE_DIR / "tests" / "fixtures" / "models"
EMBEDDINGS = SERVICE_DIR / "tests" / "fixtures" / "embeddings"
POLICIES = SERVICE_DIR / "tests" / "fixtures" / "policies"

# Feature hash of det_demo.json under config.example.yaml's pinned model
# versions. The checked-in model/embedding fixtures are keyed on this
# hash (Appendix B.3 deterministic canonicalization); the regression
# test in test_feature_hash.py pins it.
DEMO_FEATURE_HASH = "ad0cff4fad583875246e8a3cc7fdf02e0748a7e877ccc6bd9f6e7a05111c4ace"

# Default model fixture scores used when a test needs to write fixtures
# for a detection that has no checked-in model fixtures.
DEMO_SCORES = {
    "realbogus": (0.97, 0.02),
    "anomaly": (0.88, 0.05),
    "ood": (0.12, 0.03),
}


@pytest.fixture(scope="session")
def config() -> AnomalyConfig:
    """The production example configuration, loaded once per session."""
    return AnomalyConfig.from_yaml(CONFIG_PATH)


def load_det(name: str) -> DetectionInput:
    """Load a checked-in detection fixture by stem (e.g. "det_demo")."""
    return load_detection(DETECTIONS / f"{name}.json")


def pinned_hash(config: AnomalyConfig, detection: DetectionInput) -> str:
    """The feature hash the engine computes for ``detection`` under
    ``config``'s pinned model versions."""
    return compute_feature_hash(
        detection_id=detection.detection_id,
        features=detection.features,
        model_versions=config.model_versions.to_dict(),
        schema_version=config.schema_version,
        numeric_rule_version=config.numeric_rule_version,
    )


def write_model_fixture(
    models_dir: Path,
    kind: str,
    feature_hash: str,
    score: float,
    uncertainty: float,
    model_version: str,
) -> Path:
    """Write one model fixture file and return its path."""
    path = Path(models_dir) / f"{kind}_{feature_hash}.json"
    path.write_text(
        json.dumps(
            {"score": score, "uncertainty": uncertainty, "model_version": model_version},
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def write_all_model_fixtures(
    config: AnomalyConfig,
    detection: DetectionInput,
    scores: dict[str, tuple[float, float]] | None = None,
    versions: dict[str, str] | None = None,
    models_dir: Path | None = None,
) -> str:
    """Write the three model fixtures for ``detection`` into
    ``models_dir`` (default: the config's models_dir) and return the
    feature hash they are keyed on.

    ``versions`` overrides the pinned model versions written INTO the
    fixture files - used to exercise MODEL_MISMATCH (the adapter reports
    the fixture's own version, so a wrong version abstains). The file
    names are always keyed on the hash computed with the PINNED versions.
    """
    scores = scores or DEMO_SCORES
    target = Path(models_dir) if models_dir is not None else config.models_dir
    feature_hash = pinned_hash(config, detection)
    pinned = config.model_versions.to_dict()
    for kind, cfg_key in (("realbogus", "real_bogus"), ("anomaly", "anomaly"), ("ood", "ood")):
        score, unc = scores[kind]
        write_model_fixture(target, kind, feature_hash, score, unc, (versions or pinned)[cfg_key])
    return feature_hash