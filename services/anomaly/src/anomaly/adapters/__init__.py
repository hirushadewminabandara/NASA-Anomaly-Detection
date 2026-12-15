"""Fixture-backed model adapters (task SCOPE: no training, no pixels,
no catalogs, no persistence - real models arrive in a later phase).

One fixture file per model per feature hash:

    <models_dir>/realbogus_<feature_hash>.json
    <models_dir>/anomaly_<feature_hash>.json
    <models_dir>/ood_<feature_hash>.json

each carrying ``{"score": 0..1, "uncertainty": >=0,
"model_version": "<non-empty string>"}``.

Design point (task R6, AC7): an adapter reports the model_version
stored in ITS fixture file, not the version pinned in config. A fixture
whose version differs from the pinned one is exactly what the engine's
MODEL_MISMATCH abstention check must catch - so the adapters must not
silently overwrite the file's version with the pinned one.

Errors (documented, never silent):
- FixtureModelNotFound: no fixture file for this (kind, feature_hash).
  A deployment error, not an abstention; the CLI exits 1.
- FixtureInvalidError: unreadable JSON, missing/invalid fields.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

KINDS = ("realbogus", "anomaly", "ood")

_HEX = set("0123456789abcdef")


class FixtureModelNotFound(FileNotFoundError):
    """No fixture file exists for the requested model and feature hash."""


class FixtureInvalidError(ValueError):
    """A fixture file exists but violates the documented contract."""


def fixture_path(fixtures_dir: str | Path, kind: str, feature_hash: str) -> Path:
    if kind not in KINDS:
        raise FixtureInvalidError(f"unknown model kind {kind!r}; expected one of {KINDS}")
    if (
        not isinstance(feature_hash, str)
        or len(feature_hash) != 64
        or any(c not in _HEX for c in feature_hash)
    ):
        raise FixtureInvalidError(
            f"feature_hash must be a 64-char lowercase hex digest, got {feature_hash!r}"
        )
    return Path(fixtures_dir) / f"{kind}_{feature_hash}.json"


def load_model_fixture(fixtures_dir: str | Path, kind: str, feature_hash: str) -> dict[str, Any]:
    """Load and validate one model fixture. Returns
    {"score": float, "uncertainty": float, "model_version": str}."""
    path = fixture_path(fixtures_dir, kind, feature_hash)
    if not path.is_file():
        raise FixtureModelNotFound(
            f"{path}: no {kind} fixture for feature_hash {feature_hash} "
            f"(deployment error; run the fixture generator or restore the fixture set)"
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FixtureInvalidError(f"{path}: cannot read fixture: {exc}") from exc

    errors: list[str] = []
    if not isinstance(raw, dict):
        raise FixtureInvalidError(f"{path}: fixture must be a JSON object")

    score = raw.get("score")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        errors.append("score must be a number")
    elif not math.isfinite(float(score)) or not (0.0 <= float(score) <= 1.0):
        errors.append(f"score must be finite and within [0, 1], got {score}")

    uncertainty = raw.get("uncertainty")
    if not isinstance(uncertainty, (int, float)) or isinstance(uncertainty, bool):
        errors.append("uncertainty must be a number")
    elif not math.isfinite(float(uncertainty)) or float(uncertainty) < 0.0:
        errors.append(f"uncertainty must be finite and >= 0, got {uncertainty}")

    model_version = raw.get("model_version")
    if not isinstance(model_version, str) or not model_version.strip():
        errors.append("model_version must be a non-empty string")

    if errors:
        raise FixtureInvalidError(f"{path}: " + "; ".join(errors))

    return {
        "score": float(score),
        "uncertainty": float(uncertainty),
        "model_version": str(model_version).strip(),
    }


# Submodule imports last: each adapter imports load_model_fixture from
# this package, which is fully defined by the time these run.
from anomaly.adapters.fixture_anomaly import FixtureAnomalyModel  # noqa: E402
from anomaly.adapters.fixture_ood import FixtureOODModel  # noqa: E402
from anomaly.adapters.fixture_realbogus import FixtureRealBogusModel  # noqa: E402

__all__ = [
    "KINDS",
    "FixtureAnomalyModel",
    "FixtureInvalidError",
    "FixtureModelNotFound",
    "FixtureOODModel",
    "FixtureRealBogusModel",
    "fixture_path",
    "load_model_fixture",
]