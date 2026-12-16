"""SIMBAD live TAP adapter (Phase 2 Option B proof of concept).

Same CatalogAdapter shape as :mod:`crossmatch.live.gaia_dr4_live`, against
the SIMBAD TAP endpoint (parent 3.2: ``https://simbad.cds.unistra.fr/simbad/
sim-tap``, tables ``basic``/``ident``/type-morphology-diameter; local budget
1 query/s, single concurrency). The fixture ``SimbadAdapter`` is unchanged.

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

#: PoC snapshot-date header contract (scope note boundary 6).
SNAPSHOT_HEADER = "x-simbad-snapshot-date"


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


class SimbadLiveAdapter:
    """Live SIMBAD cone-search adapter (CatalogAdapter protocol)."""

    catalog = "simbad"
    _REQUIRED_COLUMNS = ("main_id", "ra", "dec")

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
        except (HttpError, TapError) as exc:
            return self._failed_result(region, str(exc))

        stale_reason = self._check_snapshot(tap_result)
        if stale_reason is not None:
            # Stale snapshots are never cached (staleness is time-dependent).
            return self._failed_result(region, stale_reason, state=CoverageState.STALE_SNAPSHOT)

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
        return self._cfg.live.release or "simbad-live" if self._cfg.live else "simbad-live"

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        table = (self._cfg.live.table if self._cfg.live else None) or "simbad.basic"
        radius_deg = radius_arcsec / 3600.0
        return (
            "SELECT main_id, ra, dec, otype, main_type "
            f"FROM {table} WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {position.ra_deg!r}, {position.dec_deg!r}, {radius_deg!r}))"
        )

    def _check_snapshot(self, tap_result: Any) -> str | None:
        """STALE_SNAPSHOT when the response exposes a snapshot date older
        than the policy age (parent 3.2 SIMBAD row; PoC header contract)."""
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

    def _rows_to_matches(
        self, rows: list[dict[str, Any]], position: CandidatePosition, radius_arcsec: float
    ) -> tuple[CatalogMatch, ...]:
        for index, row in enumerate(rows):
            missing = [column for column in self._REQUIRED_COLUMNS if row.get(column) is None]
            if missing:
                raise SchemaDriftError(
                    f"simbad response row #{index} missing required columns {missing} "
                    "(schema drift - never coerced silently)"
                )
        floor_sq = self._config.systematic_floor_arcsec ** 2
        matches: list[CatalogMatch] = []
        for row in rows:
            match = CatalogMatch(
                catalog_object_id=str(row["main_id"]),
                ra_deg=_as_float(row["ra"], "ra"),
                dec_deg=_as_float(row["dec"], "dec"),
                position_covariance=PositionCovariance.from_triplet([floor_sq, 0.0, floor_sq]),
                morphology=_morphology_from_row(row),
                extra={
                    "otype": row.get("otype"),
                    "main_type": row.get("main_type"),
                    "source_table": (self._cfg.live.table if self._cfg.live else None) or "simbad.basic",
                },
            )
            xi, eta = tangent_plane_separation_arcsec(
                position.ra_deg, position.dec_deg, match.ra_deg, match.dec_deg
            )
            if (xi * xi + eta * eta) ** 0.5 <= radius_arcsec:
                matches.append(match)
        return tuple(matches)

    def _failed_result(
        self,
        region: dict[str, Any],
        error: str,
        raw: bytes = b"",
        state: CoverageState = CoverageState.QUERY_FAILED,
    ) -> CatalogQueryResult:
        return CatalogQueryResult(
            catalog=self.catalog,
            display_name=self.display_name,
            release=self._release(),
            coverage_state=state,
            matches=(),
            retrieved_at=self._wall_clock().isoformat(timespec="seconds"),
            query_manifest_uri=f"astra-live://{self.catalog}/query-failed",
            response_sha256=hashlib.sha256(raw).hexdigest() if raw else "",
            footprint=dict(region),
            error=error,
        )