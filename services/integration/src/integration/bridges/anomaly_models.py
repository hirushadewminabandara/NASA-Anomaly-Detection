"""Anomaly model-fixture injection for the bridge feature_hash (task R2 step 3).

anomaly's config exposes ``fixtures.{models_dir, calibration_path,
embeddings_path}`` (resolved against the config file's directory); the
harness repoints ``models_dir`` + ``embeddings_path`` at its own runtime
directory (config: ``anomaly_fixture_overrides``) and this bridge writes,
for the bridge-produced feature_hash:

    <models_dir>/realbogus_<feature_hash>.json
    <models_dir>/anomaly_<feature_hash>.json
    <models_dir>/ood_<feature_hash>.json
        {"score": 0..1, "uncertainty": >=0, "model_version": <pinned>}
    <embeddings_path>
        {"embeddings": [{"feature_hash": ..., "vector": [...]}, ...]}

The ``model_version`` in each fixture MUST equal the config-pinned
version: the engine's MODEL_MISMATCH abstention compares the fixtures'
own reported versions against the pinned ones (the adapters deliberately
do NOT overwrite the file's version - anomaly adapters docstring).

Calibration stays a committed static fixture
(``fixtures/anomaly_models/conformal_calibration.json``): the conformal
quantile depends only on the score distribution, not on the feature
hash. The embedding fixture carries the bridge query vector (anomaly's
own ``flatten_numeric`` leaf flattening) plus seeded decoys so the
top-k neighbor search is non-empty and deterministic. anomaly is never
patched.

Scenario scores (recorded in fixtures/ground_truth/expected_scenario.json):
the injected fixture is a strong real point source, so realbogus is high
(0.97), the ranking-only anomaly score moderate-high (0.85), ood low
(0.15). These are SYNTHESIZED scenario values, not calibrated outputs
(Appendix B.6 calibration-owner sign-off pending; TODO.md).
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from anomaly.abstain import flatten_numeric

#: Scenario model scores (see module docstring). uncertainty >= 0.
SCENARIO_SCORES: dict[str, dict[str, float]] = {
    "realbogus": {"score": 0.97, "uncertainty": 0.03},
    "anomaly": {"score": 0.85, "uncertainty": 0.05},
    "ood": {"score": 0.15, "uncertainty": 0.02},
}

#: fixture kind -> model_versions field (anomaly adapters KINDS).
_KIND_TO_VERSION_FIELD = {
    "realbogus": "real_bogus",
    "anomaly": "anomaly",
    "ood": "ood",
}


class ModelFixtureError(ValueError):
    """Raised when model fixtures cannot be written (documented error)."""


def _seed_for(detection_id: str) -> int:
    return int(hashlib.sha256(detection_id.encode("utf-8")).hexdigest()[:8], 16)


def write_model_fixtures(
    models_dir: str | Path,
    feature_hash: str,
    model_versions: dict[str, str],
    scores: dict[str, dict[str, float]] | None = None,
) -> list[Path]:
    """Write the three hash-keyed model fixtures. Returns the paths.

    ``model_versions`` maps real_bogus/anomaly/ood to the PINNED version
    strings (from the anomaly config); each fixture carries its own
    pinned version so the engine's mismatch check passes.
    """
    scores = scores or SCENARIO_SCORES
    out_dir = Path(models_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for kind, field in _KIND_TO_VERSION_FIELD.items():
        version = model_versions.get(field)
        if not isinstance(version, str) or not version.strip():
            raise ModelFixtureError(
                f"model_versions[{field!r}] missing - cannot write the {kind} fixture"
            )
        payload: dict[str, Any] = dict(scores[kind])
        payload["model_version"] = version.strip()
        path = out_dir / f"{kind}_{feature_hash}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written


def feature_vector(features: dict[str, Any]) -> list[float]:
    """Flat numeric leaf vector via anomaly's OWN flattening (deterministic:
    sorted-key collision rule, finite floats only)."""
    flat = flatten_numeric(features)
    return [flat[name] for name in sorted(flat)]


def write_embeddings(
    embeddings_path: str | Path,
    feature_hash: str,
    features: dict[str, Any],
    detection_id: str,
    n_decoys: int = 3,
) -> Path:
    """Write the embedding reference fixture: the bridge query vector plus
    ``n_decoys`` seeded perturbations (same dimension, +-10%), so the
    engine's top-k neighbor search is non-empty and deterministic.
    """
    rng = random.Random(_seed_for(detection_id))
    vector = feature_vector(features)
    if not vector:
        raise ModelFixtureError("feature vector is empty - cannot build embeddings")
    entries: list[dict[str, Any]] = [{"feature_hash": feature_hash, "vector": vector}]
    for i in range(n_decoys):
        decoy = [round(v * (1.0 + rng.uniform(-0.10, 0.10)), 6) for v in vector]
        entries.append(
            {
                "feature_hash": hashlib.sha256(
                    f"decoy:{detection_id}:{i}".encode("utf-8")
                ).hexdigest(),
                "vector": decoy,
            }
        )
    path = Path(embeddings_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"embeddings": entries}, indent=2) + "\n", encoding="utf-8"
    )
    return path
