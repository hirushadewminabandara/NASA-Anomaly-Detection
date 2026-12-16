"""MPC live adapter (Phase 2 Option B, scope note D11).

Solar-system screen via the MPC single-object ``get-orb`` JSON API (parent
3.2: ``https://data.minorplanetcenter.net/api/get-orb``; base URL
configurable). The API is single-object and NOT used per alert in
production; the PoC exercises the resolution path only.

Parent 3.2 rules enforced here:

* resolve the candidate object **by designation when available**
  (``QueryConstraints.designation``); a position-only query without a
  designation cannot resolve an ephemeris -> ``QUERY_FAILED`` with reason
  -> engine maps to ``SCREENING_UNAVAILABLE`` - **never automatic
  clearance**;
* missing orbital covariance -> ``QUERY_FAILED`` (-> ``SCREENING_UNAVAILABLE``);
* ephemeris epoch (``elements.MJD``) older than ``snapshot_max_age_h``
  (MPC example config: 24 h, the parent's daily-refresh cadence) ->
  ``STALE_SNAPSHOT`` (-> ``SCREENING_UNAVAILABLE``);
* a definitive 404 (object not in MPC) -> ``NO_MATCH_WITHIN_COVERAGE``
  (-> ``SCREENED_CLEAR``: a genuine no-match, not a missing-covariance case);
* only a resolved object with present covariance AND a fresh epoch yields
  ``MATCHED`` with hypothesis ``KNOWN_SOLAR_SYSTEM_OBJECT`` (engine ->
  ``POSSIBLE_MOVING_OBJECT``).

PoC simplifications (scope note D11): the resolved match carries the
candidate position (ephemeris position propagation via local ASSIST/REBOUND
is a follow-up); the response JSON field contract (``objectName``,
``elements.MJD``, ``covariance``) is a first-live-run validation item. The
aperture formula mirrors the fixture MpcAdapter's parent 3.7 formula
(dt = 0). No new HTTP layer: ``HttpClient.request`` returns raw bytes; the
JSON parse happens here.
"""

from __future__ import annotations

import hashlib
import json
import math
import urllib.parse
from datetime import datetime, timezone
from typing import Any

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    CatalogQueryResult,
    CoverageState,
    Hypothesis,
    Morphology,
    QueryConstraints,
)
from crossmatch.live.base import LiveQueryAdapterBase
from crossmatch.live.http_client import HttpError
from crossmatch.live.tap_client import TapError

#: MJD epoch: 1858-11-17T00:00:00Z.
_MJD_EPOCH = datetime(1858, 11, 17, tzinfo=timezone.utc)


class MpcLiveAdapter(LiveQueryAdapterBase):
    catalog = "mpc"

    def search_radius_arcsec(self, position: CandidatePosition, constraints: QueryConstraints) -> float:
        """Parent 3.7 MPC aperture with dt = 0 (mirrors the fixture
        MpcAdapter formula; single-epoch Phase 1 candidates)."""
        var_ra = position.covariance.var_ra_arcsec2
        var_dec = position.covariance.var_dec_arcsec2
        sig_ast = math.sqrt(max(0.0, (var_ra + var_dec) / 2.0))
        sig_eph = self._cfg.ephemeris_sky_sigma_arcsec
        radius = 5.0 * math.sqrt(sig_ast * sig_ast + sig_eph * sig_eph)
        return max(self._cfg.aperture_min_arcsec, min(self._cfg.aperture_max_arcsec, radius))

    def query(
        self,
        position: CandidatePosition,
        radius_arcsec: float,
        epoch_mjd_tdb: float,
        constraints: QueryConstraints,
    ) -> CatalogQueryResult:
        region = self._region(position, radius_arcsec, epoch_mjd_tdb)
        designation = (constraints.designation or "").strip()
        if not designation:
            # Parent 3.2: position-only without a designation cannot resolve
            # an ephemeris -> never automatic clearance.
            return self._failed_result(
                region,
                "no designation available: the MPC single-object API cannot "
                "resolve an ephemeris for a position-only query (parent 3.2: "
                "never automatic clearance)",
            )

        identity = f"get-orb?designation={designation}"
        key = self._cache_key(identity, region)
        cached = self._cached(key)
        if cached is not None:
            return cached

        if not self._limiter.acquire(max_wait_s=self._cfg.live.timeout_s):
            return self._failed_result(region, "rate limiter budget exhausted within timeout_s")

        with self._guard.slot():
            endpoint = (self._cfg.live.endpoint or "").rstrip("/")
            url = f"{endpoint}/get-orb?designation={urllib.parse.quote(designation)}"
            try:
                resp = self._http.request("GET", url)
            except HttpError as exc:
                if exc.status == 404:
                    # Definitive not-found: a genuine no-match (-> SCREENED_CLEAR),
                    # NOT a missing-covariance case.
                    result = self._result(
                        state=CoverageState.NO_MATCH_WITHIN_COVERAGE,
                        matches=(),
                        region=region,
                        query_identity=identity,
                        response_sha256="",
                    )
                    self._store(key, result)
                    return result
                return self._failed_result(region, str(exc))
            except TapError as exc:  # pragma: no cover - transport typed error
                return self._failed_result(region, str(exc))

            try:
                payload = json.loads(resp.body.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                return self._failed_result(
                    region, f"get-orb response is not valid JSON: {exc}", raw=resp.body
                )
            if not isinstance(payload, dict):
                return self._failed_result(
                    region, "get-orb response is not a JSON object (schema drift)", raw=resp.body
                )

            # Ephemeris checks (parent 3.2: missing covariance or stale ->
            # SCREENING_UNAVAILABLE, never automatic clearance).
            if payload.get("covariance") is None:
                return self._failed_result(
                    region,
                    "get-orb response carries no orbital covariance "
                    "(parent 3.2: never automatic clearance)",
                    raw=resp.body,
                )
            elements = payload.get("elements")
            if not isinstance(elements, dict) or elements.get("MJD") is None:
                return self._failed_result(
                    region,
                    "get-orb response carries no ephemeris epoch (elements.MJD)",
                    raw=resp.body,
                )
            age_hours = self._ephemeris_age_hours(float(elements["MJD"]))
            max_age = self._cfg.live.snapshot_max_age_h if self._cfg.live else 24.0
            if age_hours > max_age:
                return self._failed_result(
                    region,
                    f"MPC ephemeris epoch MJD {elements['MJD']} is older than "
                    f"the policy age ({max_age}h) - STALE_SNAPSHOT, never "
                    "automatic clearance (3.2)",
                    state=CoverageState.STALE_SNAPSHOT,
                    raw=resp.body,
                )

            object_name = str(payload.get("objectName") or payload.get("designation") or designation)
            match = CatalogMatch(
                catalog_object_id=object_name,
                ra_deg=position.ra_deg,  # PoC: candidate position (propagation
                dec_deg=position.dec_deg,  # follow-up, scope note D11)
                position_covariance=self._floor_covariance(),
                morphology=Morphology.POINT,
                hypothesis=Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT,
                extra={
                    "H": elements.get("H"),
                    "G": elements.get("G"),
                    "elements_epoch_mjd": elements.get("MJD"),
                    "source": "mpc get-orb",
                },
            )
            result = self._result(
                state=CoverageState.MATCHED,
                matches=(match,),
                region=region,
                query_identity=identity,
                response_sha256=hashlib.sha256(resp.body).hexdigest(),
            )
            self._store(key, result)
            return result

    def _ephemeris_age_hours(self, mjd: float) -> float:
        now_mjd = (self._wall_clock() - _MJD_EPOCH).total_seconds() / 86400.0
        return (now_mjd - mjd) * 24.0
