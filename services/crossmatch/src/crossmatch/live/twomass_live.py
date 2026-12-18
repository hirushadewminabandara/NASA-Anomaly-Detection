"""2MASS live TAP adapter (Phase 2 Option B, scope note D8).

IRSA TAP cone search on the 2MASS PSC/XSC source table; same
``CatalogAdapter`` shape as ``adapters/twomass.py`` (the fixture adapter is
unchanged). Parent 3.2: local 1 query/s; ``OUTSIDE_FOOTPRINT``,
``BELOW_LOCAL_DEPTH`` and ``NO_MATCH_WITHIN_COVERAGE`` remain distinct -
the PoC sources OUTSIDE_FOOTPRINT from the conditional response contract
(``X-Footprint-Status: outside``); the live IRSA footprint-metadata source
is a follow-up (TODO). Column/table names are first-live-run validation
items (scope note D8).
"""

from __future__ import annotations

from typing import Any

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, Morphology
from crossmatch.live.base import LiveQueryAdapterBase, as_float


class TwoMassLiveAdapter(LiveQueryAdapterBase):
    catalog = "twomass"
    _REQUIRED_COLUMNS = ("designation", "ra", "dec")

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "fp_psc"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT designation, ra, dec, j_m, h_m, k_m "
            f"FROM {table} WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        return CatalogMatch(
            catalog_object_id=str(row["designation"]),
            ra_deg=self._required_float(row["ra"], "ra"),
            dec_deg=self._required_float(row["dec"], "dec"),
            position_covariance=self._floor_covariance(),
            morphology=Morphology.POINT,  # 2MASS PSC point sources (D8)
            mag=as_float(row.get("k_m"), "k_m"),
            mag_band="K" if row.get("k_m") is not None else None,
            extra={
                "j_m": row.get("j_m"),
                "h_m": row.get("h_m"),
                "source_table": (self._cfg.live.table if self._cfg.live else None) or "fp_psc",
            },
        )
