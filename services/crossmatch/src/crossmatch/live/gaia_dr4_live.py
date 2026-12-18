"""Gaia DR4 live TAP adapter (Phase 2 Option B proof of concept).

Implements the crossmatch ``CatalogAdapter`` protocol (adapter_protocol.py)
and returns the SAME match shape as the fixture ``GaiaDR4Adapter`` - but
queries the live Gaia TAP (parent 3.2: ``https://gea.esac.esa.int/tap-server/tap``,
sync TAP/ADQL) under the local safety budget (1 query/s) with a release+ADQL+
region cache and the 3.3 retry/circuit-breaker policy. The fixture adapter
is unchanged (offline/test path).

Tract 4 (cleanup): moved onto ``LiveQueryAdapterBase`` - the shared query
template (cache -> rate limit -> single-flight TAP -> footprint/stale
metadata checks -> required-column check -> row mapping -> state mapping)
and the shared wiring (token-bucket limiter, TTL cache, circuit breaker,
ConcurrencyGuard, HTTP/TAP clients, critical-event recording) now come from
the base, exactly as with the 4 completion-session catalogs. This is a PURE
refactor: query construction, row mapping, the ``DR4`` release default, and
the failure -> QUERY_FAILED semantics are unchanged, so the PoC test
assertions still hold.

Gaia-specific rules from parent 3.2/3.7 enforced here:

* the epoch is READ from the ``ref_epoch`` column, never inferred from the
  release name (3.2);
* a failed query is ``QUERY_FAILED``, never no-match (3.2);
* null proper motion / parallax stay null (never zero);
* empty result within coverage -> ``NO_MATCH_WITHIN_COVERAGE``.

PoC boundaries (PHASE2_LIVE_CATALOG_SCOPE.md): positional covariance uses
the configured systematic floor as a documented scaffold default (gaia_source
carries no per-source covariance columns in the PoC selection); morphology
defaults to POINT; column names are a first-live-run validation item.
"""

from __future__ import annotations

from typing import Any

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, Morphology
from crossmatch.live.base import LiveQueryAdapterBase, as_float


class GaiaDR4LiveAdapter(LiveQueryAdapterBase):
    """Live Gaia DR4 cone-search adapter (CatalogAdapter protocol).

    On ``LiveQueryAdapterBase`` (Tract 4): supplies the catalog key, the
    ADQL builder, the row -> CatalogMatch mapping, and the ``DR4`` release
    default; the base provides the query template + all shared wiring.
    """

    catalog = "gaia_dr4"
    _REQUIRED_COLUMNS = ("source_id", "ra", "dec")

    def _release(self) -> str:
        # Pre-refactor default preserved: "DR4" (the base defaults to the
        # catalog key). config.example.yaml and the tests set release="DR4".
        return self._cfg.live.release or "DR4" if self._cfg.live else "DR4"

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "gaiadr3.gaia_source"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT source_id, ra, dec, parallax, parallax_error, pmra, pmdec, "
            "pmra_error, pmdec_error, phot_g_mean_mag, ref_epoch "
            f"FROM {table} WHERE 1=CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _build_adql_table(self) -> str:
        return (self._cfg.live.table if self._cfg.live else None) or "gaiadr3.gaia_source"

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        return CatalogMatch(
            catalog_object_id=str(row["source_id"]),
            ra_deg=self._required_float(row["ra"], "ra"),
            dec_deg=self._required_float(row["dec"], "dec"),
            position_covariance=self._floor_covariance(),
            morphology=Morphology.POINT,  # documented scaffold default (scope note)
            mag=as_float(row.get("phot_g_mean_mag"), "phot_g_mean_mag"),
            mag_band="G" if row.get("phot_g_mean_mag") is not None else None,
            ref_epoch=as_float(row.get("ref_epoch"), "ref_epoch"),  # READ, never inferred
            pmra_mas_yr=as_float(row.get("pmra"), "pmra"),
            pmdec_mas_yr=as_float(row.get("pmdec"), "pmdec"),
            pmra_err_mas_yr=as_float(row.get("pmra_error"), "pmra_error"),
            pmdec_err_mas_yr=as_float(row.get("pmdec_error"), "pmdec_error"),
            parallax_mas=as_float(row.get("parallax"), "parallax"),
            parallax_err_mas=as_float(row.get("parallax_error"), "parallax_error"),
            extra={"source_table": self._build_adql_table()},
        )