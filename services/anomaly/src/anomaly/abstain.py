"""Abstention checks (task R6; parent section 3.4 failure modes).

Parent section 3.4 names the failure modes this module must contain:
distribution shift, corrupt tensor and GPU nondeterminism. The policy
is to abstain and preserve the model/config hash rather than emit a
score, and never to conflate "anomaly" with "probability".

Check order (engine applies them pre- and post-model):

1. CORRUPT_TENSOR    - NaN/Inf anywhere in the feature vector, or a
                       non-JSON-serializable feature value.
2. INSUFFICIENT_INPUT - a required feature group is missing/empty.
3. CORRUPT_TENSOR    - feature-vector schema failure (task R6 "missing
                       required fields, wrong shape, or schema
                       validation failure"): a required group whose
                       value is not a mapping, or a feature declared in
                       feature_bounds that is missing or non-numeric.
                       Runs AFTER the group check so a whole missing
                       group abstains with INSUFFICIENT_INPUT.
4. DISTRIBUTION_SHIFT - a checked numeric feature falls outside its
                       configured [min, max] bound.
5. MODEL_MISMATCH    - an adapter's reported model_version differs from
                       the config-pinned version (checked post-model).
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from anomaly.models import AbstainReason


def _walk_floats(value: Any, path: str = ""):
    """Yield (dotted_path, float) for every float in a nested structure."""
    if isinstance(value, float):
        yield path or "<root>", value
    elif isinstance(value, Mapping):
        for k, v in value.items():
            yield from _walk_floats(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            yield from _walk_floats(v, f"{path}[{i}]")


def find_nonfinite(features: Mapping[str, Any]) -> list[str]:
    """Return dotted paths of every NaN/Infinity float in the features."""
    bad: list[str] = []
    for path, f in _walk_floats(features):
        if math.isnan(f) or math.isinf(f):
            bad.append(path)
    return bad


def flatten_numeric(features: Mapping[str, Any], prefix: str = "") -> dict[str, float]:
    """Flatten nested feature groups to {leaf_name: float}.

    Leaf names are the innermost mapping keys; collisions keep the first
    occurrence in sorted-key order (deterministic). Only finite floats
    are collected - NaN/Inf are handled by find_nonfinite first.
    """
    out: dict[str, float] = {}

    def walk(value: Any, key: str | None) -> None:
        if isinstance(value, Mapping):
            for k in sorted(value, key=str):
                walk(value[k], str(k))
        elif isinstance(value, (list, tuple)):
            # Arrays are order-preserving values, not named features:
            # they are not subject to bounds checks (documented).
            pass
        elif isinstance(value, float) and math.isfinite(value) and key is not None:
            out.setdefault(key, value)
        elif isinstance(value, int) and not isinstance(value, bool) and key is not None:
            out.setdefault(key, float(value))

    for k in sorted(features, key=str):
        walk(features[k], str(k))
    return out


def check_corrupt_tensor(features: Mapping[str, Any]) -> AbstainReason | None:
    """CORRUPT_TENSOR when any feature float is NaN/Inf."""
    return AbstainReason.CORRUPT_TENSOR if find_nonfinite(features) else None


def check_insufficient_input(
    features: Mapping[str, Any], required_groups: tuple[str, ...]
) -> list[str]:
    """Names of required feature groups that are missing or empty."""
    missing: list[str] = []
    for group in required_groups:
        value = features.get(group)
        if value is None:
            missing.append(group)
        elif isinstance(value, (Mapping, list, tuple, str)) and len(value) == 0:
            missing.append(group)
    return missing


def _find_feature_leaves(features: Mapping[str, Any]) -> dict[str, Any]:
    """Map every leaf name to its raw value (same sorted-key collision
    rule as flatten_numeric, but keeping non-numeric values so the
    schema check can reject them)."""
    out: dict[str, Any] = {}

    def walk(value: Any, key: str | None) -> None:
        if isinstance(value, Mapping):
            for k in sorted(value, key=str):
                walk(value[k], str(k))
        elif key is not None:
            out.setdefault(key, value)

    for k in sorted(features, key=str):
        walk(features[k], str(k))
    return out


def check_feature_schema(
    features: Mapping[str, Any],
    required_groups: tuple[str, ...],
    feature_bounds: Mapping[str, tuple[float, float]],
) -> AbstainReason | None:
    """CORRUPT_TENSOR for feature-vector schema failures that are not
    NaN/Inf (check_corrupt_tensor) and not whole missing groups
    (check_insufficient_input - run that FIRST):

    - wrong shape: a required feature group whose value is not a mapping
    - missing required field: a feature declared in feature_bounds is
      absent from the vector
    - schema validation failure: a bounded feature is present but not a
      finite number (strings, booleans, arrays, objects)

    The parent docs name these CORRUPT_TENSOR triggers (task R6) but do
    not define "required field"; the scaffold interprets it as the
    features declared in the config's feature_bounds. Recorded in
    TODO.md (E2).
    """
    for group in required_groups:
        value = features.get(group)
        if value is not None and not isinstance(value, Mapping):
            return AbstainReason.CORRUPT_TENSOR
    leaves = _find_feature_leaves(features)
    for name in feature_bounds:
        if name not in leaves:
            return AbstainReason.CORRUPT_TENSOR
        value = leaves[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return AbstainReason.CORRUPT_TENSOR
        if not math.isfinite(float(value)):
            return AbstainReason.CORRUPT_TENSOR  # belt-and-braces; caught earlier
    return None


def check_distribution_shift(
    features: Mapping[str, Any], feature_bounds: Mapping[str, tuple[float, float]]
) -> list[str]:
    """Names of bounded features whose values fall outside [min, max].

    Features absent from the vector or from feature_bounds are not
    checked (bounds only constrain what is declared).
    """
    flat = flatten_numeric(features)
    shifted: list[str] = []
    for name, (lo, hi) in sorted(feature_bounds.items()):
        value = flat.get(name)
        if value is not None and not (lo <= value <= hi):
            shifted.append(name)
    return shifted


def check_model_mismatch(
    reported: Mapping[str, str], pinned: Mapping[str, str]
) -> list[str]:
    """Names of models whose reported version differs from the pinned one."""
    return [name for name, version in sorted(reported.items()) if pinned.get(name) != version]