"""Gaia DR4 live TAP adapter (Phase 2 Option B proof of concept).

Implements the crossmatch ``CatalogAdapter`` protocol (adapter_protocol.py)
and returns the SAME match shape as the fixture ``GaiaDR4Adapter`` - but
queries the live Gaia TAP (parent 3.2: ``https://gea.esac.esa.int/tap-server/tap``,
sync TAP/ADQL) under the local safety budget (1 query/s) with a release+ADQL+
region cache and the 3.3 retry/circuit-breaker policy. The fixture adapter
is unchanged (offline/test path).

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

import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Callable

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    CatalogQueryResult,
    CoverageState,
    Morphology,
    PositionCovariance,
    QueryConstraints,
)
from crossmatch.config import CatalogConfig, CrossmatchConfig
from crossmatch.likelihood import tangent_plane_separation_arcsec
from crossmatch.live.cache import TTLCache, normalize_key
from crossmatch.live.http_client import CircuitBreaker, CircuitOpenError, HttpClient, HttpError
from crossmatch.live.rate_limiter import TokenBucket
from crossmatch.live.tap_client import TapClient, TapError


class SchemaDriftError(RuntimeError):
    """Response shape unexpected (missing/invalid columns) -> QUERY_FAILED."""


def _as_float(value: Any, column: str) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise SchemaDriftError(
            f"column {column!r} holds non-numeric value {value!r} (schema drift)"
        ) from exc


class GaiaDR4LiveAdapter:
    """Live Gaia DR4 cone-search adapter (CatalogAdapter protocol)."""

    catalog = "gaia_dr4"
    _REQUIRED_COLUMNS = ("source_id", "ra", "dec")

    def __init__(
        self,
        config: CrossmatchConfig,
        catalog_cfg: CatalogConfig,
        *,
        clock: Callable[[], float] | None = None,
        wall_clock: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] | None = None,
        http: HttpClient | None = None,
        tap: TapClient | None = None,
    ) -> None:
        live = catalog_cfg.live
        if live is None:
            raise ValueError(f"catalog {catalog_cfg.key!r}: live mode requires live settings")
        self._config = config
        self._cfg = catalog_cfg
        self.catalog = catalog_cfg.key
        self.display_name = catalog_cfg.display_name
        mono = clock or time.monotonic
        self._wall_clock = wall_clock or (lambda: datetime.now(timezone.utc))
        self._limiter = TokenBucket(live.rate_limit_per_s, clock=mono, sleep=sleep or time.sleep)
        self._cache = TTLCache(live.cache_ttl_s, clock=mono)
        self._breaker = CircuitBreaker(clock=mono)
        #: Critical health events (3.3 auth failures). Live-ops pipeline
        #: wiring is a follow-up (TODO.md); events are recorded + surfaced.
        self.critical_events: list[dict[str, Any]] = []
        self._http = http or HttpClient(
            timeout_s=live.timeout_s,
            max_attempts=live.max_attempts,
            breaker=self._breaker,
            clock=mono,
            sleep=sleep or time.sleep,
            on_auth_failure=self._record_auth_failure,
        )
        self._tap = tap or TapClient(self._http, clock=mono, sleep=sleep or time.sleep)
        self._tap.set_endpoint(live.endpoint)

    # -- CatalogAdapter protocol -------------------------------------------

    def search_radius_arcsec(self, position: CandidatePosition, constraints: QueryConstraints) -> float:
        return self._cfg.point_source_radius_arcsec

    def query(
        self,
        position: CandidatePosition,
        radius_arcsec: float,
        epoch_mjd_tdb: float,
        constraints: QueryConstraints,
    ) -> CatalogQueryResult:
        adql = self._build_adql(position, radius_arcsec)
        region = {
            "ra_deg": position.ra_deg,
            "dec_deg": position.dec_deg,
            "radius_arcsec": radius_arcsec,
            "epoch_mjd_tdb": epoch_mjd_tdb,
        }
        key = normalize_key(self.catalog, self._release(), adql, region)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        if not self._limiter.acquire(max_wait_s=self._cfg.live.timeout_s):
            return self._failed_result(region, "rate limiter budget exhausted within timeout_s")

        try:
            tap_result = self._tap.sync_query(adql)
        except (HttpError, TapError) as exc:  # CircuitOpenError subclasses HttpError
            return self._failed_result(region, str(exc))

        try:
            matches = self._rows_to_matches(tap_result.rows, position, radius_arcsec)
        except SchemaDriftError as exc:
            return self._failed_result(region, str(exc))

        state = CoverageState.MATCHED if matches else CoverageState.NO_MATCH_WITHIN_COVERAGE
        result = CatalogQueryResult(
            catalog=self.catalog,
            display_name=self.display_name,
            release=self._release(),
            coverage_state=state,
            matches=matches,
            retrieved_at=self._wall_clock().isoformat(timespec="seconds"),
            query_manifest_uri=(
                f"astra-live://{self.catalog}/"
                f"{hashlib.sha256(adql.encode('utf-8')).hexdigest()[:16]}"
            ),
            response_sha256=hashlib.sha256(tap_result.raw).hexdigest(),
            footprint=dict(region),
            error=None,
        )
        self._cache.set(key, result)
        return result

    # -- internals ------------------------------------------------------------

    def _record_auth_failure(self, status: int) -> None:
        self.critical_events.append(
            {
                "event": "astra.catalog.auth_failure",
                "catalog": self.catalog,
                "status": status,
                "recorded_at": self._wall_clock().isoformat(timespec="seconds"),
            }
        )

    def _release(self) -> str:
        return self._cfg.live.release or "DR4" if self._cfg.live else "DR4"

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "gaiadr4.gaia_source"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT source_id, ra, dec, parallax, parallax_error, pmra, pmdec, "
            "pmra_error, pmdec_error, phot_g_mean_mag, ref_epoch "
            f"FROM {table} WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _rows_to_matches(
        self, rows: list[dict[str, Any]], position: CandidatePosition, radius_arcsec: float
    ) -> tuple[CatalogMatch, ...]:
        for index, row in enumerate(rows):
            missing = [column for column in self._REQUIRED_COLUMNS if row.get(column) is None]
            if missing:
                raise SchemaDriftError(
                    f"gaia response row #{index} missing required columns {missing} "
                    "(schema drift - never coerced silently, parent 3.2)"
                )
        floor_sq = self._config.systematic_floor_arcsec ** 2
        matches: list[CatalogMatch] = []
        for row in rows:
            match = CatalogMatch(
                catalog_object_id=str(row["source_id"]),
                ra_deg=_as_float(row["ra"], "ra"),
                dec_deg=_as_float(row["dec"], "dec"),
                position_covariance=PositionCovariance.from_triplet([floor_sq, 0.0, floor_sq]),
                morphology=Morphology.POINT,  # documented scaffold default (scope note)
                mag=_as_float(row.get("phot_g_mean_mag"), "phot_g_mean_mag"),
                mag_band="G" if row.get("phot_g_mean_mag") is not None else None,
                ref_epoch=_as_float(row.get("ref_epoch"), "ref_epoch"),  # READ, never inferred
                pmra_mas_yr=_as_float(row.get("pmra"), "pmra"),
                pmdec_mas_yr=_as_float(row.get("pmdec"), "pmdec"),
                pmra_err_mas_yr=_as_float(row.get("pmra_error"), "pmra_error"),
                pmdec_err_mas_yr=_as_float(row.get("pmdec_error"), "pmdec_error"),
                parallax_mas=_as_float(row.get("parallax"), "parallax"),
                parallax_err_mas=_as_float(row.get("parallax_error"), "parallax_error"),
                extra={"source_table": self._build_adql_table()},
            )
            xi, eta = tangent_plane_separation_arcsec(
                position.ra_deg, position.dec_deg, match.ra_deg, match.dec_deg
            )
            if (xi * xi + eta * eta) ** 0.5 <= radius_arcsec:
                matches.append(match)
        return tuple(matches)

    def _build_adql_table(self) -> str:
        return (self._cfg.live.table if self._cfg.live else None) or "gaiadr4.gaia_source"

    def _failed_result(
        self, region: dict[str, Any], error: str, raw: bytes = b""
    ) -> CatalogQueryResult:
        return CatalogQueryResult(
            catalog=self.catalog,
            display_name=self.display_name,
            release=self._release(),
            coverage_state=CoverageState.QUERY_FAILED,
            matches=(),
            retrieved_at=self._wall_clock().isoformat(timespec="seconds"),
            query_manifest_uri=f"astra-live://{self.catalog}/query-failed",
            response_sha256=hashlib.sha256(raw).hexdigest() if raw else "",
            footprint=dict(region),
            error=error,
        )