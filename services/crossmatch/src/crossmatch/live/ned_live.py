"""NED live TAP adapter (Phase 2 Option B, scope note D10).

NED TAP/ADQL on ``objdir`` (parent 3.2); same ``CatalogAdapter`` shape as
``adapters/ned.py`` (the fixture adapter is unchanged). Parent 3.2 is
stricter than for the other catalogs: **at most 1 query/s AND one automated
query at a time** - enforced by the token bucket plus the shared
``ConcurrencyGuard`` (``live.concurrency``, default 1).

NED remains an aggregator (parent 3.7): the engine's ``aggregator_suppressed``
logic is NOT bypassed here (no engine change); an engine-level test verifies
NED contributes nothing to the known logit when the underlying catalog
already matched.

Field mapping: ``otype`` -> morphology via the simple galaxy/point mapping
(same as SIMBAD); ``redshift`` in ``extra``; morphology/diameter/aliases
columns map into ``extra`` when the live service provides them (first-live-
run validation item - scope note D10). The NED TAP base URL is a
first-live-run validation item (the parent names protocol + table, not URL).
"""

from __future__ import annotations

from typing import Any

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, Morphology
from crossmatch.live.base import LiveQueryAdapterBase, as_float


class NedLiveAdapter(LiveQueryAdapterBase):
    catalog = "ned"
    _REQUIRED_COLUMNS = ("prefname", "ra", "dec")
    # NED objdir's VOTable default serialization is pre-1.3 BINARY (the
    # tap_client decodes TABLEDATA/BINARY2 only); csv is plain text and
    # parses cleanly. Live-verified 200 with 3C 273 rows (Phase 2.5/I1).
    _tap_format = "csv"

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "objdir"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT prefname, ra, dec, prefphytype, z "
            f"FROM {table} WHERE 1=CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        otype = str(row.get("prefphytype") or "").strip().upper()
        if otype.startswith("G"):
            morphology = Morphology.GALAXY
        else:
            morphology = Morphology.POINT
        return CatalogMatch(
            catalog_object_id=str(row["prefname"]),
            ra_deg=self._required_float(row["ra"], "ra"),
            dec_deg=self._required_float(row["dec"], "dec"),
            position_covariance=self._floor_covariance(),
            morphology=morphology,
            extra={
                "otype": row.get("prefphytype"),
                "redshift": row.get("z"),
                "morphology": row.get("morphology"),
                "diameter_arcsec": row.get("diameter_arcsec"),
                "aliases": row.get("aliases"),
                "source_table": (self._cfg.live.table if self._cfg.live else None) or "objdir",
            },
        )
