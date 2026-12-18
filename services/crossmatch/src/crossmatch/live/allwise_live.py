"""AllWISE live TAP adapter (Phase 2 Option B, scope note D9).

IRSA TAP cone search on the AllWISE source table; same ``CatalogAdapter``
shape as ``adapters/allwise.py`` (the fixture adapter is unchanged).
Parent 3.2: local 1 query/s; W1/W2 blending + color/morphology flags are a
follow-up (the PoC carries the mags only). Column/table names are
first-live-run validation items (scope note D9).
"""

from __future__ import annotations

from typing import Any

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, Morphology
from crossmatch.live.base import LiveQueryAdapterBase, as_float


class AllwiseLiveAdapter(LiveQueryAdapterBase):
    catalog = "allwise"
    _REQUIRED_COLUMNS = ("designation", "ra", "dec")

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "allwise_p3as_psd"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT designation, ra, dec, w1mpro, w2mpro "
            f"FROM {table} WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        return CatalogMatch(
            catalog_object_id=str(row["designation"]),
            ra_deg=self._required_float(row["ra"], "ra"),
            dec_deg=self._required_float(row["dec"], "dec"),
            position_covariance=self._floor_covariance(),
            morphology=Morphology.POINT,
            mag=as_float(row.get("w1mpro"), "w1mpro"),
            mag_band="W1" if row.get("w1mpro") is not None else None,
            extra={
                "w2mpro": row.get("w2mpro"),
                "source_table": (self._cfg.live.table if self._cfg.live else None) or "allwise_p3as_psd",
            },
        )
