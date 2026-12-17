"""SIMBAD live TAP adapter (Phase 2 Option B proof of concept).

Same CatalogAdapter shape as :mod:`crossmatch.live.gaia_dr4_live`, against
the SIMBAD TAP endpoint (parent 3.2: ``https://simbad.cds.unistra.fr/simbad/
sim-tap``, tables ``basic``/``ident``/type-morphology-diameter; local budget
1 query/s, single concurrency). The fixture ``SimbadAdapter`` is unchanged.

Tract 4 (cleanup): moved onto ``LiveQueryAdapterBase`` like the other 4
catalogs. SIMBAD keeps its two pre-base specifics: its own snapshot-date
header contract (``X-SIMBAD-Snapshot-Date``, via a ``_stale_snapshot``
override - the base's generic contract is ``x-snapshot-date``) and the
``simbad-live`` release default. Query construction, the otype -> morphology
mapping, and the failure semantics are unchanged (pure refactor).

SIMBAD-specific rules from parent 3.2 enforced here:

* mirror freshness is a required evidence field: when the response exposes
  a snapshot date (PoC contract: ``X-SIMBAD-Snapshot-Date`` header), a
  snapshot older than ``snapshot_max_age_h`` (default 6 h) yields
  ``STALE_SNAPSHOT`` - never a silent pass;
* failed query -> ``QUERY_FAILED``; empty within coverage ->
  ``NO_MATCH_WITHIN_COVERAGE``.

PoC boundaries (PHASE2_LIVE_CATALOG_SCOPE.md): the ``basic``-table column
set and the simple otype -> morphology mapping are first-live-run
validation items; the release-manifest snapshot check (3.2's 6 h cadence)
is a follow-up - staleness activates only when a response carries a
snapshot date.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, Morphology
from crossmatch.live.base import LiveQueryAdapterBase

#: PoC snapshot-date header contract (scope note boundary 6). SIMBAD keeps
#: its own header; the base's generic staleness contract is x-snapshot-date.
SNAPSHOT_HEADER = "x-simbad-snapshot-date"


def _morphology_from_row(row: dict[str, Any]) -> Morphology:
    """Simple otype/main_type -> Morphology mapping (scope note boundary 5).

    Galaxy-like identifiers -> GALAXY; everything else in the PoC selection
    -> POINT. SIMBAD's richer type system is a follow-up refinement.
    """
    otype = str(row.get("otype") or "").strip().upper()
    main_type = str(row.get("main_type") or "").strip().upper()
    if otype.startswith("G") or main_type == "GALAXY":
        return Morphology.GALAXY
    return Morphology.POINT


class SimbadLiveAdapter(LiveQueryAdapterBase):
    """Live SIMBAD cone-search adapter (CatalogAdapter protocol).

    On ``LiveQueryAdapterBase`` (Tract 4): supplies the catalog key, the
    ADQL builder, the row -> CatalogMatch mapping, the ``simbad-live``
    release default, and the SIMBAD-specific snapshot-staleness override.
    """

    catalog = "simbad"
    _REQUIRED_COLUMNS = ("main_id", "ra", "dec")

    def _release(self) -> str:
        # Pre-refactor default preserved: "simbad-live" (the base defaults to
        # the catalog key). config.example.yaml and the tests set it.
        return self._cfg.live.release or "simbad-live" if self._cfg.live else "simbad-live"

    def _stale_snapshot(self, tap_result: Any) -> str | None:
        """SIMBAD's own snapshot-date contract (``x-simbad-snapshot-date``),
        overriding the base's generic ``x-snapshot-date`` check. Same age
        policy + message semantics as the pre-refactor adapter (parent 3.2
        SIMBAD row; PoC header contract). Stale results are never cached by
        the base template (staleness is time-dependent)."""
        raw = tap_result.headers.get(SNAPSHOT_HEADER)
        if raw is None:
            return None
        try:
            snapshot = datetime.fromisoformat(raw)
        except ValueError:
            return None  # unparseable -> no staleness signal (documented)
        if snapshot.tzinfo is None:
            snapshot = snapshot.replace(tzinfo=timezone.utc)
        age_hours = (self._wall_clock() - snapshot).total_seconds() / 3600.0
        max_age = self._cfg.live.snapshot_max_age_h if self._cfg.live else 6.0
        if age_hours > max_age:
            return (
                f"SIMBAD snapshot {raw} is older than the policy age "
                f"({max_age}h) - STALE_SNAPSHOT, never a silent pass (3.2)"
            )
        return None

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "simbad.basic"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT main_id, ra, dec, otype, main_type "
            f"FROM {table} WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        return CatalogMatch(
            catalog_object_id=str(row["main_id"]),
            ra_deg=self._required_float(row["ra"], "ra"),
            dec_deg=self._required_float(row["dec"], "dec"),
            position_covariance=self._floor_covariance(),
            morphology=_morphology_from_row(row),
            extra={
                "otype": row.get("otype"),
                "main_type": row.get("main_type"),
                "source_table": (self._cfg.live.table if self._cfg.live else None) or "simbad.basic",
            },
        )