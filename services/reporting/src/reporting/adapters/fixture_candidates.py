"""Fixture loaders for the reporting scaffold (R11: offline only).

Loads §4.5 / §4.8 candidate fixtures, the naming registry stub, and the
committed §4.6 report anchor. No network, no real registry calls.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import yaml

from ..naming import RegistryStub


def load_candidate(path: str | Path) -> dict[str, Any]:
    """Load a candidate fixture (JSON) - §4.5 or §4.8 shaped."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_registry_stub(path: str | Path) -> RegistryStub:
    return RegistryStub.load(path)


def load_report_anchor(fixtures_dir: str | Path) -> dict[str, Any]:
    """Load the committed §4.6 report anchor (YAML) for the strict structure
    test (mirrors the exoplanet schema-anchor pattern)."""
    anchor_path = Path(fixtures_dir) / "reports" / "sample_report_draft.yaml"
    return yaml.safe_load(anchor_path.read_text(encoding="utf-8"))


def transit_with_toi_koi(candidate: dict[str, Any]) -> dict[str, Any]:
    """Deep copy of a §4.8 transit candidate with ``registry.toi_koi_match``
    set true - drives the REDISCOVERY mapping (Tract 5 D8 / §9.2)."""
    copied = copy.deepcopy(candidate)
    copied.setdefault("registry", {})["toi_koi_match"] = True
    return copied