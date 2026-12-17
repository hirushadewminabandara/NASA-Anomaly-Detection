"""MAST product access (parent §3.8 source matrix + retrieval calls, D1/D2).

TWO PATHS, one module:

1. PRODUCTION (documented, NEVER executed in the scaffold): ``astroquery.mast.
   Observations`` + ``lightkurve``. The imports are GUARDED (optional) - the
   test suite never imports them and never touches the network. ``production_
   search`` mirrors the exact §3.8 call shape (query_criteria ->
   get_unique_product_list -> filter_products(SCIENCE, fits); cloud-first in
   us-east-1 via enable_cloud_dataset + get_cloud_uris; MAST fallback carrying
   a ``cloud_fallback_reason``) and raises if the optional deps are absent.

2. FIXTURE-BACKED (used by tests): ``discover_products_fixture`` returns
   product metadata derived from the target/mission with NO network, and
   ``adapters.fixture_lightcurves`` loads the synthetic LC/TPF/registry
   fixtures. First-live-run validation is a human-only gate (D1).

Column contract (§3.8): TIME, SAP_FLUX, PDCSAP_FLUX, TIMECORR, QUALITY,
FLUX_ERROR. Missing PDCSAP falls back to SAP only with ``photometry_source=
SAP`` flagged (separate calibration); a missing TPF yields CENTROID_UNAVAILABLE.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- guarded production imports (documented boundary; never required offline) ---
try:  # pragma: no cover - production path only
    from astroquery.mast import Observations  # type: ignore

    _HAS_ASTROQUERY = True
except Exception:  # pragma: no cover
    Observations = None  # type: ignore
    _HAS_ASTROQUERY = False

try:  # pragma: no cover - production path only
    import lightkurve as lk  # type: ignore

    _HAS_LIGHTKURVE = True
except Exception:  # pragma: no cover
    lk = None  # type: ignore
    _HAS_LIGHTKURVE = False

MISSIONS = ("TESS", "KEPLER", "K2")
PRODUCT_TYPES = ("lightcurve", "tpf", "dv")
COLUMN_CONTRACT = ("TIME", "SAP_FLUX", "PDCSAP_FLUX", "TIMECORR", "QUALITY", "FLUX_ERROR")


@dataclass
class MastProduct:
    product_id: str
    mission: str
    product_type: str  # lightcurve | tpf | dv
    author: str = "SPOC"
    sector: int | None = None
    quarter: int | None = None
    campaign: int | None = None
    cadence: str = "short"
    uri: str = ""
    sha256: str | None = None
    version: str | None = None
    columns: list[str] = field(default_factory=lambda: list(COLUMN_CONTRACT))


def validate_column_contract(columns: list[str]) -> tuple[bool, list[str]]:
    """Check an LC column set against the §3.8 contract. Returns
    (ok, missing_required). TIME + at least one flux column are required."""
    cols = {c.upper() for c in columns}
    missing = [c for c in ("TIME",) if c not in cols]
    if not ({"SAP_FLUX", "PDCSAP_FLUX"} & cols):
        missing.append("SAP_FLUX|PDCSAP_FLUX")
    return (len(missing) == 0), missing


def select_products(
    products: list[MastProduct],
    mission: str | None = None,
    product_types: list[str] | None = None,
) -> list[MastProduct]:
    """Filter discovered products by mission and product type."""
    out = products
    if mission is not None:
        out = [p for p in out if p.mission == mission]
    if product_types is not None:
        out = [p for p in out if p.product_type in product_types]
    return out


def production_search(  # pragma: no cover - production path, never run offline
    target: str,
    mission: str,
    cadence: str = "short",
    author: str = "SPOC",
    sector: list[int] | None = None,
    quarter: list[int] | None = None,
    cloud_provider: str | None = None,
    cloud_region: str | None = None,
) -> list[MastProduct]:
    """PRODUCTION MAST discovery - documented §3.8 call shape, NOT executed in
    the scaffold. Raises RuntimeError when astroquery/lightkurve are absent.

    Reference shape (parent §3.8 "Real retrieval and analysis calls")::

        obs = Observations.query_criteria(target_name=target,
                                          obs_collection=mission,
                                          dataproduct_type="timeseries")
        products = Observations.get_unique_product_list(obs)
        products = Observations.filter_products(products,
                                                productType="SCIENCE",
                                                extension="fits")
        if cloud_provider and cloud_region == "us-east-1":
            Observations.enable_cloud_dataset(provider=cloud_provider)
            cloud_uris = Observations.get_cloud_uris(products)
            # persist URI + product version + SHA-256 in the raw manifest;
            # on cloud failure fall back to MAST with cloud_fallback_reason.
        search = lk.search_lightcurve(target, mission=mission, cadence=cadence,
                                      author=author, sector=sector, quarter=quarter)
    """
    if not (_HAS_ASTROQUERY and _HAS_LIGHTKURVE):
        raise RuntimeError(
            "production MAST path requires astroquery + lightkurve; the "
            "scaffold is fixture-backed (see PHASE2_EXOPLANET_SCOPE.md D1)"
        )
    raise RuntimeError("unreachable")  # pragma: no cover


def discover_products_fixture(
    target: str,
    mission: str,
    product_types: list[str] | None = None,
    author: str = "SPOC",
    sector: int | None = None,
    cadence: str = "short",
) -> list[MastProduct]:
    """Fixture-backed product discovery (NO network). Returns one metadata
    product per requested type, derived from the target/mission. Validates the
    mission; used by tests to exercise the discovery API shape offline."""
    if mission not in MISSIONS:
        raise ValueError(f"unsupported mission {mission!r}; expected one of {MISSIONS}")
    types = product_types or list(PRODUCT_TYPES)
    for t in types:
        if t not in PRODUCT_TYPES:
            raise ValueError(f"unsupported product type {t!r}; expected one of {PRODUCT_TYPES}")
    slug = target.replace(" ", "_").lower()
    return [
        MastProduct(
            product_id=f"{mission.lower()}-{slug}-{t}-fixture",
            mission=mission,
            product_type=t,
            author=author,
            sector=sector,
            cadence=cadence,
            uri=f"fixture://{mission.lower()}/{slug}/{t}",
            version="fixture-1",
        )
        for t in types
    ]