"""JSON export (§9.4: schema-validated canonical UTF-8 JSON; R7 round-trip).

The export is the canonical JSON of the full report document (Appendix B.3
rules - D3). Round-trip: ``Report.from_dict(json.loads(bytes))`` is
identity-stable for reports whose floats carry <= 12 significant digits
(guaranteed for derived values by build-time canonical rounding; fixture
values comply).
"""

from __future__ import annotations

import json
from pathlib import Path

from .canonical import canonical_json
from .models import Report


def export_report_json(report: Report) -> bytes:
    """Canonical UTF-8 JSON bytes of the full report document."""
    return canonical_json(report.to_dict()).encode("utf-8")


def report_from_json(data: bytes | str) -> Report:
    """Parse exported JSON back into a Report (strict §4.6 key sets)."""
    return Report.from_dict(json.loads(data))


def write_export_json(report: Report, path: str | Path) -> str:
    """Write the canonical JSON export; returns the ``file://`` URI recorded
    in ``exports.json_uri`` (D9: production uses immutable object-store URIs)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(export_report_json(report))
    return target.resolve().as_uri()