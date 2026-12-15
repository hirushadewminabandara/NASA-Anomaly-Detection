"""Priority-input resolution (task R9; parent section 3.6).

The parent priority formula consumes A (anomaly score, produced by this
module) plus C, R, U, F, E (class utility, rarity, urgency, feasibility,
evidence quality). Parent section 4.5 carries no fields for C/R/U/F/E;
the upstream producer is unresolved (triage TODO item 1). This module is
that upstream producer's scaffold: it resolves the five inputs with a
documented priority order and never invents derivations from raw
features (deriving them would require the catalog, cadence and SSO
screening modules that do not exist yet - recorded in TODO.md).

Resolution order (documented simplification, task R9 "or fixture-provided"):

1. ``detection.priority_inputs`` - fixture-provided values, used as-is.
2. ``features.priority_inputs`` - an upstream producer's block inside the
   feature vector; all five keys must be present and 0..1 floats.
3. ``config.priority_input_defaults`` - declared scaffold defaults
   (provisional, config-driven).

The returned block is field-for-field identical to
``services/triage`` models.PriorityInputs (class_utility, rarity,
urgency, feasibility, evidence_quality - all float). Input A is NOT in
this block; triage reads it from scores.anomaly_score.
"""

from __future__ import annotations

from typing import Any, Mapping

from anomaly.config import PRIORITY_INPUT_FIELDS, AnomalyConfig
from anomaly.models import DetectionInput, PriorityInputsBlock


def _valid_block(raw: Any) -> PriorityInputsBlock | None:
    """Return a block when raw carries all five 0..1 floats, else None.

    Accepts both forms: an already-typed PriorityInputsBlock (the shape
    ``DetectionInput.priority_inputs`` has after load_detection - the
    documented "fixture-provided values, used as-is" source) and a raw
    mapping (the shape ``features.priority_inputs`` has inside a feature
    vector). A typed block is range-checked again, never trusted blind.
    """
    if isinstance(raw, PriorityInputsBlock):
        values = raw.to_dict()
    elif isinstance(raw, Mapping):
        values = {}
        for name in PRIORITY_INPUT_FIELDS:
            value = raw.get(name)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                return None
            f = float(value)
            if not (0.0 <= f <= 1.0):
                return None
            values[name] = f
    else:
        return None
    return PriorityInputsBlock(**values)


def resolve_priority_inputs(
    detection: DetectionInput, config: AnomalyConfig
) -> tuple[PriorityInputsBlock, str]:
    """Resolve C/R/U/F/E per the documented order. Returns
    (block, source) with source in {"fixture", "features", "config"}."""
    block = _valid_block(detection.priority_inputs)
    if block is not None:
        return block, "fixture"
    features: Mapping[str, Any] = detection.features or {}
    block = _valid_block(features.get("priority_inputs"))
    if block is not None:
        return block, "features"
    return config.priority_input_defaults, "config"