"""Fixture-backed catalog adapters (Phase 1 section 3).

One adapter per required catalog: Gaia DR4, 2MASS, AllWISE, NED, SIMBAD, MPC.
All adapters are fixture-backed - no network access, no external services
(PHASE1_SPECIFICATION section 3: "Recorded fixtures are authoritative in
tests"). Fixture layout (requirement R2):

    tests/fixtures/catalogs/<catalog>_<candidate_id>.json

Fixture schema (documented in README.md):

    {
      "catalog": "<catalog key, must match the adapter>",
      "release": "<release label, e.g. DR4 / 2026-12-13-snapshot>",
      "retrieved_at": "<ISO-8601 timestamp>",
      "coverage_state": "<parent section 3.7 CoverageState enum value>",
      "local_depth_mag": <float or null>,
      "footprint": {...},
      "error": <string or null, used with QUERY_FAILED>,
      "matches": [ <CatalogMatch fields, see _parse_match> ]
    }

The engine filters nothing: adapters apply the section 3.7 retrieval
aperture (tangent-plane separation <= radius) and return only in-aperture
matches for MATCHED states.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    CatalogQueryResult,
    CoverageState,
    Hypothesis,
    Morphology,
    PositionCovariance,
    QueryConstraints,
)
from crossmatch.config import CatalogConfig, CrossmatchConfig
from crossmatch.fixture_uri import fixture_display_path
from crossmatch.likelihood import tangent_plane_separation_arcsec


class FixtureError(RuntimeError):
    """Raised when a fixture is missing, malformed, or inconsistent."""


class FixtureCatalogAdapter:
    """Shared base for the six Phase 1 fixture-backed adapters.

    Subclasses customize: display name defaults, fixture validation hooks,
    and (for MPC) the search-radius formula.
    """

    catalog: str = ""
    display_name: str = ""

    def __init__(self, config: CrossmatchConfig, catalog_cfg: CatalogConfig) -> None:
        self._config = config
        self._cfg = catalog_cfg
        self.catalog = catalog_cfg.key
        self.display_name = catalog_cfg.display_name

    # -- aperture ---------------------------------------------------------

    def search_radius_arcsec(self, position: CandidatePosition, constraints: QueryConstraints) -> float:
        """Static per-catalog point-source aperture from config (section 3.7
        retrieval-only defaults). MPC overrides this."""
        return self._cfg.point_source_radius_arcsec

    # -- fixture loading ----------------------------------------------------

    def fixture_path(self, candidate_id: str) -> Path:
        return self._config.resolve(
            self._config.fixture_dir / f"{self.catalog}_{candidate_id}.json"
        )

    def query(
        self,
        position: CandidatePosition,
        radius_arcsec: float,
        epoch_mjd_tdb: float,
        constraints: QueryConstraints,
    ) -> CatalogQueryResult:
        path = self.fixture_path(self._candidate_id_from(position, constraints))
        if not path.is_file():
            raise FixtureError(
                f"missing fixture for catalog {self.catalog!r}: {path} "
                "(fixtures are authoritative; create tests/fixtures/catalogs/<catalog>_<candidate_id>.json)"
            )
        raw_bytes = path.read_bytes()
        response_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        raw = json.loads(raw_bytes.decode("utf-8"))
        self._validate_fixture(raw, path)

        state = CoverageState(raw["coverage_state"])
        release = str(raw.get("release", "unknown"))
        retrieved_at = raw.get("retrieved_at")
        local_depth = raw.get("local_depth_mag")
        footprint = raw.get("footprint") or {}
        error = raw.get("error")

        matches: tuple[CatalogMatch, ...] = ()
        if state is CoverageState.MATCHED:
            parsed = [self._parse_match(m) for m in (raw.get("matches") or [])]
            matches = tuple(m for m in parsed if _within_radius(position, m, radius_arcsec))

        # Machine-independent display (2026-12-17 CI fix): package-relative,
        # else repo-root-relative, else absolute - see crossmatch/fixture_uri.py.
        uri = f"astra-fixture://{fixture_display_path(path)}"
        return CatalogQueryResult(
            catalog=self.catalog,
            display_name=self.display_name,
            release=release,
            coverage_state=state,
            matches=matches,
            local_depth_mag=float(local_depth) if local_depth is not None else None,
            retrieved_at=str(retrieved_at) if retrieved_at else None,
            query_manifest_uri=uri,
            response_sha256=response_sha256,
            footprint=footprint,
            error=str(error) if error else None,
        )

    # -- hooks --------------------------------------------------------------

    def _candidate_id_from(self, position: CandidatePosition, constraints: QueryConstraints) -> str:
        """Fixture addressing needs the candidate id, which travels on the
        query constraints (see QueryConstraints.candidate_id)."""
        if not constraints.candidate_id:
            raise FixtureError("candidate id not provided to adapter query (QueryConstraints.candidate_id)")
        return constraints.candidate_id

    def _validate_fixture(self, raw: dict[str, Any], path: Path) -> None:
        if raw.get("catalog") != self.catalog:
            raise FixtureError(
                f"{path}: fixture catalog {raw.get('catalog')!r} != adapter {self.catalog!r}"
            )
        if "coverage_state" not in raw:
            raise FixtureError(f"{path}: fixture missing coverage_state")
        try:
            CoverageState(raw["coverage_state"])
        except ValueError as exc:
            raise FixtureError(f"{path}: invalid coverage_state {raw['coverage_state']!r}") from exc

    def _parse_match(self, raw: dict[str, Any]) -> CatalogMatch:
        required = ("catalog_object_id", "ra_deg", "dec_deg", "covariance_arcsec2", "morphology")
        missing = [k for k in required if raw.get(k) is None]
        if missing:
            raise FixtureError(f"catalog {self.catalog}: match missing fields {missing}")
        hyp_raw = raw.get("hypothesis")
        hypothesis = Hypothesis(hyp_raw) if hyp_raw else None
        morph = Morphology(raw["morphology"])
        extra = dict(raw.get("extra") or {})
        for k, v in raw.items():
            if k not in required and k not in {
                "catalog_object_id", "ra_deg", "dec_deg", "covariance_arcsec2", "morphology",
                "mag", "mag_band", "ref_epoch", "pmra_mas_yr", "pmdec_mas_yr",
                "pmra_err_mas_yr", "pmdec_err_mas_yr", "parallax_mas", "parallax_err_mas",
                "radial_velocity_kms", "radial_velocity_err_kms", "r90_arcsec",
                "hypothesis", "extra",
            }:
                extra[k] = v
        return CatalogMatch(
            catalog_object_id=str(raw["catalog_object_id"]),
            ra_deg=float(raw["ra_deg"]),
            dec_deg=float(raw["dec_deg"]),
            position_covariance=PositionCovariance.from_triplet(raw["covariance_arcsec2"]),
            morphology=morph,
            mag=float(raw["mag"]) if raw.get("mag") is not None else None,
            mag_band=str(raw["mag_band"]) if raw.get("mag_band") else None,
            ref_epoch=float(raw["ref_epoch"]) if raw.get("ref_epoch") is not None else None,
            pmra_mas_yr=float(raw["pmra_mas_yr"]) if raw.get("pmra_mas_yr") is not None else None,
            pmdec_mas_yr=float(raw["pmdec_mas_yr"]) if raw.get("pmdec_mas_yr") is not None else None,
            pmra_err_mas_yr=float(raw["pmra_err_mas_yr"]) if raw.get("pmra_err_mas_yr") is not None else None,
            pmdec_err_mas_yr=float(raw["pmdec_err_mas_yr"]) if raw.get("pmdec_err_mas_yr") is not None else None,
            parallax_mas=float(raw["parallax_mas"]) if raw.get("parallax_mas") is not None else None,
            parallax_err_mas=float(raw["parallax_err_mas"]) if raw.get("parallax_err_mas") is not None else None,
            radial_velocity_kms=float(raw["radial_velocity_kms"]) if raw.get("radial_velocity_kms") is not None else None,
            radial_velocity_err_kms=float(raw["radial_velocity_err_kms"]) if raw.get("radial_velocity_err_kms") is not None else None,
            r90_arcsec=float(raw["r90_arcsec"]) if raw.get("r90_arcsec") is not None else None,
            hypothesis=hypothesis,
            extra=extra,
        )


def _within_radius(position: CandidatePosition, match: CatalogMatch, radius_arcsec: float) -> bool:
    xi, eta = tangent_plane_separation_arcsec(
        position.ra_deg, position.dec_deg, match.ra_deg, match.dec_deg
    )
    return (xi * xi + eta * eta) ** 0.5 <= radius_arcsec


from crossmatch.adapters.gaia_dr4 import GaiaDR4Adapter  # noqa: E402
from crossmatch.adapters.twomass import TwoMassAdapter  # noqa: E402
from crossmatch.adapters.allwise import AllwiseAdapter  # noqa: E402
from crossmatch.adapters.ned import NedAdapter  # noqa: E402
from crossmatch.adapters.simbad import SimbadAdapter  # noqa: E402
from crossmatch.adapters.mpc import MpcAdapter  # noqa: E402

_ADAPTER_TYPES: dict[str, type[FixtureCatalogAdapter]] = {
    "gaia_dr4": GaiaDR4Adapter,
    "twomass": TwoMassAdapter,
    "allwise": AllwiseAdapter,
    "ned": NedAdapter,
    "simbad": SimbadAdapter,
    "mpc": MpcAdapter,
}


def build_adapters(config: CrossmatchConfig) -> dict[str, Any]:
    """Instantiate one adapter per configured required catalog.

    Phase 2 Option B (PoC): catalogs configured ``mode: live`` get their
    live adapter (``crossmatch.live``); fixture mode is byte-for-byte
    unchanged. Live adapters satisfy the same CatalogAdapter protocol
    (structural typing), so the engine loop is mode-transparent.
    """
    adapters: dict[str, Any] = {}
    for key, cls in _ADAPTER_TYPES.items():
        if key not in config.catalogs:
            continue
        catalog_cfg = config.catalogs[key]
        if catalog_cfg.mode == "live":
            from crossmatch.live import build_live_adapter

            adapters[key] = build_live_adapter(config, catalog_cfg)
        else:
            adapters[key] = cls(config, catalog_cfg)
    return adapters