#!/usr/bin/env python
"""Regenerate the committed deterministic cutout fixtures (resolved Q2/Q3).

Usage:
    cd services/ingest/rapid_replay_adapter
    uv run python scripts/regenerate_cutouts.py

Reads tests/fixtures/valid_alert.json and produces
tests/fixtures/cutouts/<source_product_id>_science.fits and
_source.fits via the SAME generator the replay uses. Output is
byte-identical for the same input (deterministic seeded streams); the
committed fixtures are therefore reproducible from text alone.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rapid_replay_adapter.cutouts import generate_cutouts_for_alert
from rapid_replay_adapter.models import SyntheticAlert


def main() -> int:
    alert_doc = json.loads((ROOT / "tests" / "fixtures" / "valid_alert.json").read_text(encoding="utf-8"))
    alert = SyntheticAlert.model_validate(alert_doc)
    out_dir = ROOT / "tests" / "fixtures" / "cutouts"
    products = generate_cutouts_for_alert(alert, out_dir)
    total = 0
    for product in products:
        size = product.path.stat().st_size
        total += size
        print(f"{product.kind}: {product.path.name} {size} B sha256={product.sha256}")
    print(f"total: {total} B ({len(products)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
