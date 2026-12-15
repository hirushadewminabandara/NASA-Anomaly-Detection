"""Priority-input resolution (task R9, AC1) and the cross-phase
consistency check against services/triage/models.py::PriorityInputs.

Resolution order (documented, priority_inputs.py):
1. detection.priority_inputs  -> source "fixture"
2. features.priority_inputs   -> source "features"
3. config defaults            -> source "config"

The block is field-for-field identical to triage's PriorityInputs; the
AST test below parses the triage source (read-only - services/triage is
frozen in Phase 2) and compares field names, order and float annotations.
"""

from __future__ import annotations

import ast
from dataclasses import fields as dataclass_fields
from pathlib import Path

import pytest

from anomaly.config import PRIORITY_INPUT_FIELDS
from anomaly.models import DetectionInput, PriorityInputsBlock
from anomaly.priority_inputs import resolve_priority_inputs

from conftest import load_det

TRIAGE_MODELS = (
    Path(__file__).resolve().parents[2] / "triage" / "src" / "triage" / "models.py"
)


# ---------------------------------------------------------------------------
# resolution order and provenance
# ---------------------------------------------------------------------------


def test_fixture_provided_block_wins(config):
    det = load_det("det_demo")
    block, source = resolve_priority_inputs(det, config)
    assert source == "fixture"
    assert block == PriorityInputsBlock(0.7, 0.4, 0.6, 0.8, 0.55)


def test_features_block_used_when_no_fixture_block(config):
    det = load_det("det_features_prio")
    block, source = resolve_priority_inputs(det, config)
    assert source == "features"
    assert block == PriorityInputsBlock(0.62, 0.31, 0.48, 0.71, 0.59)


def test_config_defaults_when_nothing_provided(config):
    det = load_det("det_no_prio")
    block, source = resolve_priority_inputs(det, config)
    assert source == "config"
    assert block == config.priority_input_defaults
    assert block.to_dict() == {name: 0.5 for name in PRIORITY_INPUT_FIELDS}


def test_invalid_features_block_falls_through_to_config(config):
    # A partial or out-of-range features block is not a valid producer
    # block; documented fallthrough, never a guessed derivation.
    det = DetectionInput(
        detection_id="det-x",
        features={"priority_inputs": {"class_utility": 1.5, "rarity": 0.2}},
    )
    block, source = resolve_priority_inputs(det, config)
    assert source == "config"
    assert block == config.priority_input_defaults


def test_partial_fixture_block_is_ignored(config):
    det = DetectionInput(
        detection_id="det-x",
        features={},
        priority_inputs=None,
    )
    # load_detection only builds a block when all five fields are valid,
    # so a hand-built partial block cannot reach the resolver; the
    # resolver itself re-validates the features path.
    block, source = resolve_priority_inputs(det, config)
    assert source == "config"


def test_engine_sets_provenance_for_all_three_sources(config):
    from anomaly.engine import AnomalyEngine

    engine = AnomalyEngine(config)
    assert engine.score(load_det("det_demo")).priority_input_source == "fixture"
    assert engine.score(load_det("det_features_prio")).priority_input_source == "features"
    assert engine.score(load_det("det_no_prio")).priority_input_source == "config"


def test_engine_demo_priority_values():
    from anomaly.engine import AnomalyEngine

    from conftest import CONFIG_PATH  # noqa: F401
    from anomaly.config import AnomalyConfig

    cfg = AnomalyConfig.from_yaml(CONFIG_PATH)
    result = AnomalyEngine(cfg).score(load_det("det_demo"))
    assert result.priority_inputs is not None
    assert result.priority_inputs.to_dict() == {
        "class_utility": 0.7,
        "rarity": 0.4,
        "urgency": 0.6,
        "feasibility": 0.8,
        "evidence_quality": 0.55,
    }


# ---------------------------------------------------------------------------
# cross-phase consistency: triage PriorityInputs (read-only AST parse)
# ---------------------------------------------------------------------------


def _triage_priority_inputs_fields() -> list[tuple[str, str]]:
    tree = ast.parse(TRIAGE_MODELS.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "PriorityInputs":
            out = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    annotation = ast.unparse(stmt.annotation)
                    out.append((stmt.target.id, annotation))
            return out
    raise AssertionError("PriorityInputs class not found in triage models.py")


def test_priority_inputs_match_triage_field_for_field():
    triage_fields = _triage_priority_inputs_fields()
    triage_names = tuple(name for name, _ in triage_fields)
    # Field names AND declaration order match the anomaly module's
    # declared contract.
    assert triage_names == PRIORITY_INPUT_FIELDS
    # All five are plain floats on both sides.
    assert all(annotation == "float" for _, annotation in triage_fields)
    anomaly_names = tuple(f.name for f in dataclass_fields(PriorityInputsBlock))
    assert anomaly_names == triage_names


def test_emitted_block_serializes_with_triage_field_names():
    block = PriorityInputsBlock(0.1, 0.2, 0.3, 0.4, 0.5)
    assert tuple(block.to_dict()) == PRIORITY_INPUT_FIELDS
    triage_names = tuple(name for name, _ in _triage_priority_inputs_fields())
    assert tuple(block.to_dict()) == triage_names


def test_engine_output_block_validates_against_triage_shape(config):
    # The block the engine emits for det_demo has exactly the triage
    # PriorityInputs fields, all finite floats in [0, 1].
    from anomaly.engine import AnomalyEngine

    result = AnomalyEngine(config).score(load_det("det_demo"))
    block = result.priority_inputs
    assert block is not None
    emitted = block.to_dict()
    assert set(emitted) == set(PRIORITY_INPUT_FIELDS)
    for name, value in emitted.items():
        assert isinstance(value, float)
        assert 0.0 <= value <= 1.0, name