"""Data models for the exoplanet track (parent §3.8 / §4.8).

Type-hinted dataclasses (R13). The :class:`TransitCandidate` schema matches
the parent §4.8 ``astra.transit.candidate.v1`` synthetic JSON **verbatim** -
no invented fields (R11). Nullable fields are ``None`` (JSON null), never
zero-filled (§4.1: unknown values are null, never zero).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

# --------------------------------------------------------------------------
# Dispositions (§4.8 VettingDisposition enum) + registry tiers (crossmatch)
# --------------------------------------------------------------------------
DISPOSITION_PLANET_CANDIDATE = "PLANET_CANDIDATE"
DISPOSITION_ECLIPSING_BINARY = "ECLIPSING_BINARY"
DISPOSITION_BACKGROUND_EB = "BACKGROUND_EB"
DISPOSITION_STELLAR_VARIABILITY = "STELLAR_VARIABILITY"
DISPOSITION_INSTRUMENTAL = "INSTRUMENTAL"
DISPOSITION_INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
DISPOSITION_UNKNOWN = "UNKNOWN"

VALID_DISPOSITIONS = frozenset(
    {
        DISPOSITION_PLANET_CANDIDATE,
        DISPOSITION_ECLIPSING_BINARY,
        DISPOSITION_BACKGROUND_EB,
        DISPOSITION_STELLAR_VARIABILITY,
        DISPOSITION_INSTRUMENTAL,
        DISPOSITION_INCOMPLETE_EVIDENCE,
        DISPOSITION_UNKNOWN,
    }
)

TIER_CONFIRMED = "CONFIRMED"
TIER_PROBABLE = "PROBABLE"
TIER_AMBIGUOUS = "AMBIGUOUS"
TIER_NO_MATCH = "NO_MATCH"
TIER_REDISCOVERY = "REDISCOVERY"

SCHEMA_VERSION = "astra.transit-candidate.v1"
STATUS_PENDING_REVIEW = "PENDING_REVIEW"


# --------------------------------------------------------------------------
# Input / preprocessing
# --------------------------------------------------------------------------
@dataclass
class LightCurve:
    """A (possibly multi-sector) light curve. ``flux`` is the primary
    photometry column (PDCSAP preferred; SAP only with ``photometry_source``
    flagged - §3.8 failure containment). Raw columns are retained, never
    zero-filled (§3.8 item 1, §4.1)."""

    time: np.ndarray  # BJD-TDB days
    flux: np.ndarray  # normalized ~1.0 out of transit; dips during transit
    flux_err: np.ndarray
    timecorr: np.ndarray | None = None
    quality: np.ndarray | None = None
    sap_flux: np.ndarray | None = None
    pdcsap_flux: np.ndarray | None = None
    photometry_source: str = "PDCSAP"  # "PDCSAP" | "SAP"
    target_id: str = ""
    mission: str = "TESS"  # TESS | KEPLER | K2
    author: str = "SPOC"
    sector: int | None = None
    cadence_seconds: float = 120.0

    def __post_init__(self) -> None:
        self.time = np.asarray(self.time, dtype=float)
        self.flux = np.asarray(self.flux, dtype=float)
        self.flux_err = np.asarray(self.flux_err, dtype=float)
        if self.timecorr is not None:
            self.timecorr = np.asarray(self.timecorr, dtype=float)
        if self.quality is not None:
            self.quality = np.asarray(self.quality, dtype=np.int64)
        if self.sap_flux is not None:
            self.sap_flux = np.asarray(self.sap_flux, dtype=float)
        if self.pdcsap_flux is not None:
            self.pdcsap_flux = np.asarray(self.pdcsap_flux, dtype=float)

    @property
    def n_points(self) -> int:
        return int(self.time.size)

    @property
    def baseline_days(self) -> float:
        return float(self.time[-1] - self.time[0]) if self.time.size > 1 else 0.0


@dataclass
class PreprocessedLightCurve:
    """Output of preprocessing (§3.8 item 1): flattened/normalized flux with
    raw columns + every transformation preserved for replay (D3)."""

    time: np.ndarray
    flux: np.ndarray  # flattened + normalized (the search input)
    flux_err: np.ndarray
    quality: np.ndarray | None = None
    timecorr: np.ndarray | None = None
    raw_flux: np.ndarray | None = None  # retained pre-transform flux
    raw_flux_err: np.ndarray | None = None  # retained pre-transform error (flux_err is normalized to flux units)
    kept_indices: np.ndarray | None = None  # raw indices surviving outlier removal
    photometry_source: str = "PDCSAP"
    sector_offsets: list[float] = field(default_factory=list)  # stitch w/o hiding offsets
    flatten_window_samples: int = 0
    outliers_removed: int = 0
    replay_record: dict[str, Any] = field(default_factory=dict)
    target_id: str = ""
    mission: str = "TESS"
    author: str = "SPOC"
    sector: int | None = None
    cadence_seconds: float = 120.0


# --------------------------------------------------------------------------
# Search results
# --------------------------------------------------------------------------
@dataclass
class BLSResult:
    """BLS best-fit + periodogram (§3.8 item 2)."""

    period_days: float
    epoch_bjd_tdb: float
    depth_ppm: float
    duration_hours: float
    transit_count: int
    bls_depth_snr: float
    bls_sde: float
    depth_error_ppm: float | None = None
    period_error_days: float | None = None
    duration_error_hours: float | None = None
    epoch_error_days: float | None = None
    in_transit_mask: np.ndarray | None = None
    periodogram: np.ndarray | None = None  # power over the period grid
    period_grid: np.ndarray | None = None
    passed_gates: bool = False
    gate_detail: dict[str, Any] = field(default_factory=dict)
    periodogram_uri: str = ""


@dataclass
class TLSResult:
    """TLS corroboration on BLS-masked residuals (§3.8 item 3)."""

    tls_sde: float | None = None
    period_days: float | None = None
    corroborates: bool = False
    disagreement: bool = False
    harmonics_tested: list[float] = field(default_factory=list)
    model_comparison: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------
# Vetting
# --------------------------------------------------------------------------
@dataclass
class CentroidStats:
    """In/out/difference-image photocenter comparison (§3.8 item 5)."""

    z_centroid: float | None = None
    centroid_method: str = "moments_in_out_and_difference_image"
    in_offset_arcsec: float | None = None
    out_offset_arcsec: float | None = None
    available: bool = False  # False -> CENTROID_UNAVAILABLE (never a pass)
    reason: str | None = None


@dataclass
class VettingMetrics:
    """Raw vetting quantities (§3.8 items 4-6)."""

    odd_even_depth_difference_ppm: float | None = None
    odd_even_significance: float | None = None  # Z_oe
    secondary_eclipse_significance: float | None = None
    vshape_flag: bool = False
    vshape_slope: float | None = None
    centroid: CentroidStats | None = None
    contamination_ratio: float | None = None
    background_eb_feasible: bool | None = None
    dilution_corrected_depth_ppm: float | None = None
    variability_ratio: float | None = None  # out-of-transit scatter / depth
    out_of_transit_scatter_ppm: float | None = None


@dataclass
class VettingResult:
    """Vetting outcome + classifier disposition (§3.8 items 4-7)."""

    disposition: str
    planet_candidate_probability: float | None
    hard_gates_passed: bool
    metrics: VettingMetrics
    abstain_reason: str | None = None
    model_version: str = "transit-vetter-6"
    centroid_method: str = "moments_in_out_and_difference_image"


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------
@dataclass
class RegistryMatch:
    """A single registry hit (one source)."""

    source: str  # nasa_exoplanet_archive | tess_eb | toi_koi
    match_id: str
    period_days: float | None = None
    epoch_bjd_tdb: float | None = None
    posterior: float = 0.0
    tier: str = TIER_NO_MATCH
    is_toi_koi: bool = False
    period_agreement: bool = False
    harmonic: float = 1.0


@dataclass
class RegistryResult:
    """Combined registry crossmatch (§3.8 registry likelihood + item 8)."""

    confirmed_planet_match_posterior: float = 0.0
    tess_eb_match_posterior: float = 0.0
    toi_koi_match: str | None = None
    best_match: RegistryMatch | None = None
    tier: str = TIER_NO_MATCH
    rediscovery: bool = False
    blocks_new_discovery: bool = False  # True when Confirmed/Probable identity match
    matches: list[RegistryMatch] = field(default_factory=list)
    exoplanet_archive_query_manifest: str | None = None
    tess_eb_query_manifest: str | None = None


# --------------------------------------------------------------------------
# TransitCandidate (§4.8 verbatim)
# --------------------------------------------------------------------------
@dataclass
class TargetInfo:
    """§4.8 ``target`` block."""

    target_id: str
    tic_id: str | None = None
    ra_icrs_deg: float | None = None
    dec_icrs_deg: float | None = None
    position_uncertainty_arcsec: float | None = None
    mission: str = "TESS"
    sectors: list[int] = field(default_factory=list)
    author: str = "SPOC"
    cadence_seconds: float = 120.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_id": self.target_id,
            "tic_id": self.tic_id,
            "ra_icrs_deg": self.ra_icrs_deg,
            "dec_icrs_deg": self.dec_icrs_deg,
            "position_uncertainty_arcsec": self.position_uncertainty_arcsec,
            "mission": self.mission,
            "sectors": list(self.sectors),
            "author": self.author,
            "cadence_seconds": self.cadence_seconds,
        }


@dataclass
class SearchInfo:
    """§4.8 ``search`` block."""

    period_days: float
    epoch_bjd_tdb: float
    depth_ppm: float
    duration_hours: float
    bls_depth_snr: float
    bls_sde: float
    transit_count: int
    periodogram_uri: str
    folded_lightcurve_uri: str
    period_error_days: float | None = None
    epoch_error_days: float | None = None
    depth_error_ppm: float | None = None
    duration_error_hours: float | None = None
    tls_sde: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "period_days": self.period_days,
            "period_error_days": self.period_error_days,
            "epoch_bjd_tdb": self.epoch_bjd_tdb,
            "epoch_error_days": self.epoch_error_days,
            "depth_ppm": self.depth_ppm,
            "depth_error_ppm": self.depth_error_ppm,
            "duration_hours": self.duration_hours,
            "duration_error_hours": self.duration_error_hours,
            "bls_depth_snr": self.bls_depth_snr,
            "bls_sde": self.bls_sde,
            "tls_sde": self.tls_sde,
            "transit_count": self.transit_count,
            "periodogram_uri": self.periodogram_uri,
            "folded_lightcurve_uri": self.folded_lightcurve_uri,
        }


@dataclass
class VettingInfo:
    """§4.8 ``vetting`` block."""

    disposition: str
    planet_candidate_probability: float | None
    hard_gates_passed: bool
    model_version: str
    odd_even_depth_difference_ppm: float | None = None
    odd_even_significance: float | None = None
    secondary_eclipse_significance: float | None = None
    centroid_shift_significance: float | None = None
    centroid_method: str = "moments_in_out_and_difference_image"
    centroid_manifest_uri: str | None = None
    contamination_ratio: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "disposition": self.disposition,
            "planet_candidate_probability": self.planet_candidate_probability,
            "odd_even_depth_difference_ppm": self.odd_even_depth_difference_ppm,
            "odd_even_significance": self.odd_even_significance,
            "secondary_eclipse_significance": self.secondary_eclipse_significance,
            "centroid_shift_significance": self.centroid_shift_significance,
            "centroid_method": self.centroid_method,
            "centroid_manifest_uri": self.centroid_manifest_uri,
            "contamination_ratio": self.contamination_ratio,
            "hard_gates_passed": self.hard_gates_passed,
            "model_version": self.model_version,
        }


@dataclass
class RegistryInfo:
    """§4.8 ``registry`` block."""

    confirmed_planet_match_posterior: float | None = None
    tess_eb_match_posterior: float | None = None
    toi_koi_match: str | None = None
    exoplanet_archive_query_manifest: str | None = None
    tess_eb_query_manifest: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirmed_planet_match_posterior": self.confirmed_planet_match_posterior,
            "tess_eb_match_posterior": self.tess_eb_match_posterior,
            "toi_koi_match": self.toi_koi_match,
            "exoplanet_archive_query_manifest": self.exoplanet_archive_query_manifest,
            "tess_eb_query_manifest": self.tess_eb_query_manifest,
        }


@dataclass
class TransitCandidate:
    """The §4.8 ``astra.transit.candidate.v1`` record (verbatim field set)."""

    candidate_id: str
    assertion_version: int
    target: TargetInfo
    search: SearchInfo
    vetting: VettingInfo
    registry: RegistryInfo
    evidence_hash: str
    replay_manifest_uri: str
    status: str = STATUS_PENDING_REVIEW
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "candidate_id": self.candidate_id,
            "assertion_version": self.assertion_version,
            "target": self.target.to_dict(),
            "search": self.search.to_dict(),
            "vetting": self.vetting.to_dict(),
            "registry": self.registry.to_dict(),
            "evidence_hash": self.evidence_hash,
            "replay_manifest_uri": self.replay_manifest_uri,
            "status": self.status,
        }