"""Naming tool (§9.2, D6): provisional internal designation
``ASTRA-YYYY-NNNNNN`` with collision check against a fixture registry stub.

- The sequence width is a **minimum, not a cap** (§9.2) - 6 digits minimum,
  longer sequences validate.
- Allocation is deterministic given the stub state: next sequence = max
  (existing sequence for the year) + 1.
- Collision: an explicit request for an existing designation raises
  :class:`NamingCollisionError` carrying the matching records + posteriors
  (§9.2: "collisions return matches and posteriors; they are not silently
  overwritten").
- ``registry_object_id`` / ``official_designation`` stay null until the real
  registry returns them (human-only submission, D11). ASTRA does not invent a
  planet name or convert a model label into an official name (§9.2).

**Allocation boundary (D6):** production allocates transactionally with a
database sequence + unique constraint (§9.2). This scaffold has no
persistence (D10), so allocation is fixture/in-memory only - documented, not
simulated as persistent. The external-registry collision check (TNS/NED/
SIMBAD/NASA Exoplanet Archive/ExoFOP/MPC per §9.2) is represented by the
fixture stub; live checks are deferred (TODO.md).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Width is a minimum, not a cap (§9.2): 6+ digits.
DESIGNATION_RE = re.compile(r"^ASTRA-(\d{4})-(\d{6,})$")


class NamingCollisionError(ValueError):
    """Raised when a designation collides with an existing registry record."""

    def __init__(self, designation: str, matches: list[dict[str, Any]]) -> None:
        super().__init__(
            f"designation {designation!r} collides with {len(matches)} existing "
            f"record(s): {matches}"
        )
        self.designation = designation
        self.matches = matches


@dataclass(frozen=True)
class RegistryStub:
    """Fixture representation of the configured external registry records
    (§9.2): rows of {designation, source, posterior, ...}."""

    designations: tuple[dict[str, Any], ...]

    @classmethod
    def load(cls, path: str | Path) -> "RegistryStub":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or "existing_designations" not in raw:
            raise ValueError("registry stub must be a mapping with 'existing_designations'")
        rows = raw["existing_designations"]
        if not isinstance(rows, list):
            raise ValueError("registry stub 'existing_designations' must be a list")
        for row in rows:
            if not isinstance(row, dict) or "designation" not in row:
                raise ValueError(f"registry stub row missing 'designation': {row!r}")
            validate_designation(str(row["designation"]))
        return cls(designations=tuple(rows))


def validate_designation(designation: str) -> tuple[int, int]:
    """Validate the §9.2 format; returns (year, sequence)."""
    match = DESIGNATION_RE.match(designation)
    if match is None:
        raise ValueError(
            f"invalid designation format {designation!r} (expected ASTRA-YYYY-NNNNNN)"
        )
    return int(match.group(1)), int(match.group(2))


def check(stub: RegistryStub, designation: str) -> None:
    """Collision check: raises :class:`NamingCollisionError` with the matching
    records + posteriors when the designation already exists."""
    validate_designation(designation)  # format first, then uniqueness
    matches = [row for row in stub.designations
               if row.get("designation") == designation]
    if matches:
        raise NamingCollisionError(designation, list(matches))


def allocate(stub: RegistryStub, year: int, min_width: int = 6) -> str:
    """Deterministic next designation for ``year``: max existing sequence + 1.

    ``min_width`` is the §9.2 minimum width (6); longer existing sequences
    widen the allocation (width is a minimum, not a cap).
    """
    if not isinstance(year, int) or year < 1000 or year > 9999:
        raise ValueError(f"designation year must be a 4-digit int, got {year!r}")
    sequences = [
        seq for (y, seq) in (validate_designation(str(row["designation"]))
                             for row in stub.designations)
        if y == year
    ]
    next_seq = (max(sequences) + 1) if sequences else 1
    width = max(min_width, len(str(next_seq)))
    return f"ASTRA-{year}-{next_seq:0{width}d}"


def allocate_and_check(stub: RegistryStub, year: int, min_width: int = 6) -> str:
    """Allocate + re-check (belt-and-braces: max+1 is always free against the
    stub; the check guards allocation-logic regressions)."""
    designation = allocate(stub, year, min_width)
    check(stub, designation)
    return designation