"""Shared live-adapter wiring + failure semantics (Phase 2 Option B).

``LiveQueryAdapterBase`` holds the per-catalog live layer (token-bucket rate
limiter, TTL cache, circuit breaker, ``ConcurrencyGuard``, HTTP/TAP clients,
critical-event recording) and the shared failure/metadata helpers every
live adapter needs:

* ``QUERY_FAILED`` with reason on transport/schema failure (3.2/3.3);
* ``NO_MATCH_WITHIN_COVERAGE`` on empty-in-coverage;
* conditional ``OUTSIDE_FOOTPRINT`` / ``STALE_SNAPSHOT`` from response
  metadata (generic ``X-Footprint-Status`` / ``X-Snapshot-Date`` contracts,
  scope note D8-D11);
* critical health events on 401/403 (3.3).

Subclasses supply the catalog key, the ADQL builder, and the row ->
``CatalogMatch`` mapping (the ``query()`` template handles cache, rate
limit, single-flight, metadata checks, parse, state mapping). MPC overrides
``query()`` for its JSON protocol (scope note D11).

``gaia_dr4_live`` / ``simbad_live`` predate the base and stay untouched
(pushed, 103 tests green - zero regression risk); refactoring them onto
the base is a TODO cleanup.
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
from crossmatch.live.http_client import CircuitBreaker, HttpClient, HttpError
from crossmatch.live.rate_limiter import ConcurrencyGuard, TokenBucket
from crossmatch.live.tap_client import TapClient, TapError

#: Conditional response-metadata contracts (scope note D8-D11). SIMBAD keeps
#: its own X-SIMBAD-Snapshot-Date contract (pushed, tested).
FOOTPRINT_HEADER = "x-footprint-status"
SNAPSHOT_HEADER = "x-snapshot-date"


class SchemaDriftError(RuntimeError):
    """Response shape unexpected (missing/invalid columns) -> QUERY_FAILED."""


def as_float(value: Any, column: str) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise SchemaDriftError(
            f"column {column!r} holds non-numeric value {value!r} (schema drift)"
        ) from exc


class LiveQueryAdapterBase:
    """Shared wiring + query template for live TAP catalog adapters."""

    catalog = ""
    _REQUIRED_COLUMNS: tuple[str, ...] = ()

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
        self._guard = ConcurrencyGuard(live.concurrency)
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
        """Template: cache -> rate limit -> single-flight TAP query ->
        metadata checks -> parse -> state mapping -> cache (3.2/3.3/3.7)."""
        adql = self._build_adql(position, radius_arcsec)
        region = self._region(position, radius_arcsec, epoch_mjd_tdb)
        key = self._cache_key(adql, region)
        cached = self._cached(key)
        if cached is not None:
            return cached
        if not self._limiter.acquire(max_wait_s=self._cfg.live.timeout_s):
            return self._failed_result(region, "rate limiter budget exhausted within timeout_s")
        with self._guard.slot():
            try:
                tap_result = self._tap.sync_query(adql, fmt=getattr(self, "_tap_format", "votable"))
            except (HttpError, TapError) as exc:  # CircuitOpenError subclasses HttpError
                return self._failed_result(region, str(exc))
            footprint = self._footprint_status(tap_result)
            if footprint == "outside":
                return self._failed_result(
                    region,
                    "catalog reports the position outside the surveyed footprint "
                    "(OUTSIDE_FOOTPRINT, 3.7)",
                    state=CoverageState.OUTSIDE_FOOTPRINT,
                    raw=tap_result.raw,
                )
            stale = self._stale_snapshot(tap_result)
            if stale is not None:
                return self._failed_result(
                    region, stale, state=CoverageState.STALE_SNAPSHOT, raw=tap_result.raw
                )
            try:
                self._check_required_columns(tap_result.rows)
                matches = tuple(
                    m
                    for m in (self._row_to_match(r) for r in tap_result.rows)
                    if self._within_radius(position, m, radius_arcsec)
                )
            except SchemaDriftError as exc:
                return self._failed_result(region, str(exc), raw=tap_result.raw)
        state = CoverageState.MATCHED if matches else CoverageState.NO_MATCH_WITHIN_COVERAGE
        result = self._result(
            state=state,
            matches=matches,
            region=region,
            query_identity=adql,
            response_sha256=hashlib.sha256(tap_result.raw).hexdigest(),
        )
        self._store(key, result)
        return result

    # -- subclass hooks ------------------------------------------------------

    def _build_adql(self, position: CandidatePosition, radius_arcsec: float) -> str:
        raise NotImplementedError

    def _row_to_match(self, row: dict[str, Any]) -> CatalogMatch:
        raise NotImplementedError

    # -- shared helpers ------------------------------------------------------

    def _release(self) -> str:
        return (self._cfg.live.release or self.catalog) if self._cfg.live else self.catalog

    def _record_auth_failure(self, status: int) -> None:
        self.critical_events.append(
            {
                "event": "astra.catalog.auth_failure",
                "catalog": self.catalog,
                "status": status,
                "recorded_at": self._wall_clock().isoformat(timespec="seconds"),
            }
        )

    def _region(self, position: CandidatePosition, radius_arcsec: float, epoch_mjd_tdb: float) -> dict[str, Any]:
        return {
            "ra_deg": position.ra_deg,
            "dec_deg": position.dec_deg,
            "radius_arcsec": radius_arcsec,
            "epoch_mjd_tdb": epoch_mjd_tdb,
        }

    def _cache_key(self, query_identity: str, region: dict[str, Any]) -> str:
        return normalize_key(self.catalog, self._release(), query_identity, region)

    def _cached(self, key: str) -> CatalogQueryResult | None:
        value = self._cache.get(key)
        return value if isinstance(value, CatalogQueryResult) else None

    def _store(self, key: str, result: CatalogQueryResult) -> None:
        self._cache.set(key, result)

    def _footprint_status(self, tap_result: Any) -> str | None:
        raw = tap_result.headers.get(FOOTPRINT_HEADER)
        if raw is None:
            return None
        return raw.strip().lower() or None

    def _stale_snapshot(self, tap_result: Any) -> str | None:
        """STALE_SNAPSHOT when the response exposes a snapshot date older
        than the policy age (conditional contract; scope note D8-D11)."""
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
                f"{self.catalog} snapshot {raw} is older than the policy age "
                f"({max_age}h) - STALE_SNAPSHOT, never a silent pass (3.2)"
            )
        return None

    def _check_required_columns(self, rows: list[dict[str, Any]]) -> None:
        for index, row in enumerate(rows):
            missing = [column for column in self._REQUIRED_COLUMNS if row.get(column) is None]
            if missing:
                raise SchemaDriftError(
                    f"{self.catalog} response row #{index} missing required columns "
                    f"{missing} (schema drift - never coerced silently, parent 3.2)"
                )

    @staticmethod
    def _required_float(value: Any, column: str) -> float:
        """as_float for REQUIRED columns (the template's required-column
        check already ran; a null here is still drift, never a silent 0)."""
        result = as_float(value, column)
        if result is None:
            raise SchemaDriftError(f"column {column!r} is null but required (schema drift)")
        return result

    def _floor_covariance(self) -> PositionCovariance:
        """Documented scaffold default: systematic-floor covariance (scope
        note D8; gaia_source-style services carry no per-source covariance
        in the PoC selection)."""
        floor_sq = self._config.systematic_floor_arcsec ** 2
        return PositionCovariance.from_triplet([floor_sq, 0.0, floor_sq])

    def _within_radius(self, position: CandidatePosition, match: CatalogMatch, radius_arcsec: float) -> bool:
        xi, eta = tangent_plane_separation_arcsec(
            position.ra_deg, position.dec_deg, match.ra_deg, match.dec_deg
        )
        return (xi * xi + eta * eta) ** 0.5 <= radius_arcsec

    def _result(
        self,
        *,
        state: CoverageState,
        matches: tuple[CatalogMatch, ...],
        region: dict[str, Any],
        query_identity: str,
        response_sha256: str,
        error: str | None = None,
    ) -> CatalogQueryResult:
        return CatalogQueryResult(
            catalog=self.catalog,
            display_name=self.display_name,
            release=self._release(),
            coverage_state=state,
            matches=matches,
            retrieved_at=self._wall_clock().isoformat(timespec="seconds"),
            query_manifest_uri=(
                f"astra-live://{self.catalog}/"
                f"{hashlib.sha256(query_identity.encode('utf-8')).hexdigest()[:16]}"
            ),
            response_sha256=response_sha256,
            footprint=dict(region),
            error=error,
        )

    def _failed_result(
        self,
        region: dict[str, Any],
        error: str,
        *,
        state: CoverageState = CoverageState.QUERY_FAILED,
        raw: bytes = b"",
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
