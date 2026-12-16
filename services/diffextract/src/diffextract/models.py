"""Typed contracts for the image differencing + source extraction scaffold.

Parent section 3.4 ("Source extraction and photometry" row) requires
detections with PSF/aperture/Kron photometry, shapes, covariance, local
depth and upper limits, with positive AND negative residuals retained
(section 3.5 point 3). The emitted :class:`DetectionRecord` projects the
parent section 4.3 Avro ``astra.detection.v1`` record exactly, plus a
documented extension block carrying the section 4.4 Parquet columns that
section 4.3 does not define (``source_id``, ``observation_date``,
``survey``, ``bandpass_version``, ``ingested_at_ms``) - recorded in
TODO.md per the E2 policy (record, never guess into a parent schema).

All arrays are in-memory only (task R11): the engine never writes to
disk; the CLI serializes JSON to stdout.
"""

from __future__ import annotations

import enum
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

import numpy as np
from astropy.wcs import WCS


class RegistrationError(ValueError):
    """Raised when a WCS cannot be built or validated for alignment (R2).

    The engine converts this into a BAD_ASTROMETRY region rejection
    rather than an unhandled crash; the CLI maps it to exit 1.
    """


class MeasurementStatus(str, enum.Enum):
    """Section 4.3 measurement_status enum (UNKNOWN included for schema
    fidelity). Non-detection, zero flux, masked pixel and unavailable
    measurement are different states (section 3.5 point 3)."""

    MEASURED = "MEASURED"
    NON_DETECTION = "NON_DETECTION"
    MASKED = "MASKED"
    UNAVAILABLE = "UNAVAILABLE"
    SATURATED = "SATURATED"
    UNKNOWN = "UNKNOWN"


class PhotometryMethod(str, enum.Enum):
    """Section 4.3 photometry.method enum."""

    PSF = "PSF"
    APERTURE = "APERTURE"
    KRON = "KRON"
    SEGMENTATION = "SEGMENTATION"
    TRAIL = "TRAIL"
    FORCED = "FORCED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ExposureInput:
    """One exposure: in-memory pixels, variance plane, WCS and metadata.

    ``variance`` is required. Fixture products carry a uniform effective
    variance (NOISEADU^2 from the header) - the "effective covariance
    approximation" section 3.5 point 2 allows; real products carry
    resampled pixel covariance. ``mask`` is an optional upstream bad-pixel
    mask (True = bad). ``wcs``/``wcs_error`` are mutually exclusive: a
    corrupt header yields wcs=None plus the reason (R2).
    """

    exposure_id: str
    data: np.ndarray
    variance: np.ndarray
    wcs: WCS | None
    wcs_error: str | None
    mjd_tdb: float
    exptime: float
    filter_id: str
    bandpass_version: str
    survey: str
    saturation_level_adu: float | None = None
    psf_sigma_pix: float | None = None
    mask: np.ndarray | None = None


@dataclass(frozen=True)
class ReferenceProduct:
    """Deep same-band reference built from quality-screened exposures (R1).

    ``epochs`` is the sorted list of contributing MJD-TDB values so a
    transient in the template is detectable as provenance (section 3.5
    point 1), never silently averaged away. ``coverage_mask`` is True
    where at least one valid exposure contributed (documented scaffold
    definition; the full coverage-utility model is cross-match's input,
    not this module's).
    """

    data: np.ndarray
    variance: np.ndarray
    coverage_mask: np.ndarray
    psf_sigma_pix: float
    epochs: tuple[float, ...]
    contamination_flags: tuple[str, ...]
    quality_flags: tuple[str, ...]
    n_exposures: int
    #: WCS of the aligned (reference) grid. The difference product lives
    #: on this grid: after any registration shift, the science WCS no
    #: longer describes the science array, so detections are positioned
    #: with the reference WCS. All stack exposures must share one WCS
    #: (reference_builder enforces it).
    wcs: WCS | None = None


@dataclass(frozen=True)
class AlignmentReport:
    """WCS-based registration record (R2).

    ``input_offsets_*`` are the science-vs-reference WCS mismatches at
    the image center BEFORE any shift; ``residual_offset_*`` are what
    remains AFTER the applied scipy shift. ``bad_astrometry`` is True
    when the residual exceeds the configured threshold or a WCS was
    structurally invalid; the engine then flags or rejects the region
    (never treats nominal sigma as valid, section 3.4).
    """

    science_wcs_valid: bool
    reference_wcs_valid: bool
    input_offsets_pix: tuple[float, float]
    input_offsets_arcsec: tuple[float, float]
    residual_offset_pix: tuple[float, float]
    residual_offset_arcsec: float
    bad_astrometry: bool
    shifted: bool
    reason: str | None
    algorithm_version: str


@dataclass(frozen=True)
class DifferenceProduct:
    """PSF-matched difference (R3).

    ``algorithm`` is ``"simplified_psf_match"`` (config-pinned; the
    parent names SFFT default / ZOGY fallback - TODO gap). ``sign`` is
    ``"science_minus_reference"``: section 4.1's only convention.
    ``variance`` propagates var_sci + var_ref_conv plus the configured
    PSF-match inflation term (documented approximation, README).
    """

    data: np.ndarray
    variance: np.ndarray
    mask: np.ndarray
    wcs: WCS | None
    psf_sigma_pix: float
    kernel_sigma_pix: float
    algorithm: str
    sign: str
    alignment: AlignmentReport


@dataclass(frozen=True)
class QualityFlags:
    """R6 quality flags. PERSISTENCE/GHOST are stubs: the real masks come
    from upstream calibration in production; the scaffold accepts an
    optional mask input and flags overlap (TODO.md)."""

    saturated: bool = False
    bad_astrometry: bool = False
    psf_mismatch: bool = False
    persistence: bool = False
    ghost: bool = False

    def active(self) -> tuple[str, ...]:
        names: list[str] = []
        for name in ("saturated", "bad_astrometry", "psf_mismatch", "persistence", "ghost"):
            if getattr(self, name):
                names.append(name.upper())
        return tuple(names)


@dataclass(frozen=True)
class Candidate:
    """One extraction candidate (R4): position, polarity, segment and
    covariance in pixel space. ``covariance_pix2`` is (cov_xx, cov_xy,
    cov_yy) in pixel^2 from the segmentation moments (effective
    covariance approximation, section 3.5 point 2)."""

    x_pix: float
    y_pix: float
    ra_deg: float
    dec_deg: float
    polarity: int  # +1 positive residual, -1 negative residual
    snr: float  # peak S/N within the segment
    segment_label: int
    segment_mask: np.ndarray
    covariance_pix2: tuple[float, float, float]


@dataclass(frozen=True)
class PhotometryResult:
    """Multi-method photometry for one candidate (R5).

    Primary method is KRON when a segmentation is available, else PSF.
    Alternative measurements (PSF fit flux, aperture series) are retained
    per section 3.5 point 3 ("retain alternative measurements"). The
    curve-of-growth correction is applied to the small-aperture flux and
    the growth curve is kept in ``growth_curve`` provenance.
    """

    method: PhotometryMethod
    flux_adu: float | None
    flux_err_adu: float | None
    flux_njy: float | None
    flux_error_njy: float | None
    mag_ab: float | None
    mag_error_ab: float | None
    snr: float | None
    is_upper_limit: bool
    limiting_flux_njy_5sigma: float | None
    measurement_status: MeasurementStatus
    kron_radius_pix: float | None
    kron_radius_arcsec: float | None
    r90_arcsec: float | None
    shape_a_arcsec: float | None
    shape_b_arcsec: float | None
    shape_theta_deg: float | None
    trail_length_arcsec: float | None  # None: trail fitting deferred (TODO)
    psf_fit_flux_adu: float | None
    aperture_fluxes_adu: tuple[float, ...]
    growth_curve: tuple[tuple[float, float], ...]  # (radius_pix, enclosed_flux_adu)
    cog_correction_applied: bool
    quality_flags: QualityFlags
    measurement_status_reason: str | None


@dataclass(frozen=True)
class PositionCovariance:
    """Section 4.3 position_covariance record (arcsec^2 + systematic floor)."""

    cov_alpha_star_arcsec2: float
    cov_alpha_delta_arcsec2: float
    cov_delta_arcsec2: float
    systematic_floor_arcsec: float


@dataclass(frozen=True)
class PhotometryBlock:
    """Section 4.3 photometry record."""

    method: str
    filter_id: str
    flux_njy: float | None
    flux_error_njy: float | None
    mag_ab: float | None
    mag_error_ab: float | None
    snr: float | None
    is_upper_limit: bool
    limiting_flux_njy_5sigma: float | None
    measurement_status: str


@dataclass(frozen=True)
class ShapeBlock:
    """Section 4.3 shape record."""

    a_arcsec: float | None
    b_arcsec: float | None
    theta_deg: float | None
    kron_radius_arcsec: float | None
    r90_arcsec: float | None
    trail_length_arcsec: float | None


@dataclass(frozen=True)
class DetectionRecord:
    """One emitted detection: the section 4.3 Avro record plus the
    documented section 4.4 extension block.

    ``to_avro_dict()`` is the pure section 4.3 projection (nested records
    exactly as the vendored astra.detection.v1.avsc declares); ``to_dict()``
    adds the ``extension`` block (source_id, observation_date, survey,
    bandpass_version, ingested_at_ms - Parquet columns section 4.3 does
    not carry; TODO.md). ``object_id`` is always None here: linking
    detections into objects is the association module's job, not this
    module's.
    """

    detection_id: str
    event_id: str
    object_id: str | None
    source_product_id: str
    native_detection_id: str
    ra_icrs_deg: float
    dec_icrs_deg: float
    healpix_nside64: int
    epoch_mjd_tdb: float
    position_covariance: PositionCovariance
    photometry: PhotometryBlock
    shape: ShapeBlock
    quality_flags: tuple[str, ...]
    features_uri: str
    run_manifest_uri: str
    input_sha256: str
    extension: Mapping[str, Any] = field(default_factory=dict)

    def to_avro_dict(self) -> dict[str, Any]:
        return {
            "detection_id": self.detection_id,
            "event_id": self.event_id,
            "object_id": self.object_id,
            "source_product_id": self.source_product_id,
            "native_detection_id": self.native_detection_id,
            "ra_icrs_deg": float(self.ra_icrs_deg),
            "dec_icrs_deg": float(self.dec_icrs_deg),
            "healpix_nside64": int(self.healpix_nside64),
            "epoch_mjd_tdb": float(self.epoch_mjd_tdb),
            "position_covariance": asdict(self.position_covariance),
            "photometry": asdict(self.photometry),
            "shape": asdict(self.shape),
            "quality_flags": list(self.quality_flags),
            "features_uri": self.features_uri,
            "run_manifest_uri": self.run_manifest_uri,
            "input_sha256": self.input_sha256,
        }

    def to_dict(self) -> dict[str, Any]:
        out = self.to_avro_dict()
        out["extension"] = dict(self.extension)
        return out


@dataclass(frozen=True)
class ForcedResult:
    """One forced-aperture measurement (R5, forced_photometry).

    Forced photometry at given positions serves light curves and
    re-measurement (section 4.4's companion ``science.forced_photometry``
    table). Non-detections are distinct states: NON_DETECTION with
    ``is_upper_limit=True`` and a null flux, never a zero flux
    (section 3.5 point 3).
    """

    x_pix: float
    y_pix: float
    flux_adu: float | None
    flux_err_adu: float | None
    flux_njy: float | None
    snr: float | None
    is_upper_limit: bool
    limiting_flux_njy_5sigma: float | None
    measurement_status: MeasurementStatus
    quality_flags: tuple[str, ...]
    #: Sky position of the forced measurement (populated when a WCS is
    #: provided; the Step 1 spec requires ra/dec in the forced output).
    ra_deg: float | None = None
    dec_deg: float | None = None


@dataclass(frozen=True)
class ExtractionResult:
    """The engine's in-memory output (R11): detections + products +
    alignment + reference summary + quality summary. No pixel arrays are
    serialized; ``to_dict()`` is JSON-safe."""

    run_id: str
    detections: tuple[DetectionRecord, ...]
    difference: DifferenceProduct | None
    alignment: AlignmentReport
    reference: ReferenceProduct | None
    quality_summary: dict[str, Any]
    config_hash: str
    module_version: str
    region_rejected: bool
    rejection_reason: str | None

    def to_dict(self) -> dict[str, Any]:
        diff = None
        if self.difference is not None:
            diff = {
                "shape": list(self.difference.data.shape),
                "algorithm": self.difference.algorithm,
                "sign": self.difference.sign,
                "kernel_sigma_pix": float(self.difference.kernel_sigma_pix),
                "psf_sigma_pix": float(self.difference.psf_sigma_pix),
            }
        ref = None
        if self.reference is not None:
            ref = {
                "n_exposures": int(self.reference.n_exposures),
                "epochs": [float(e) for e in self.reference.epochs],
                "psf_sigma_pix": float(self.reference.psf_sigma_pix),
                "contamination_flags": list(self.reference.contamination_flags),
                "quality_flags": list(self.reference.quality_flags),
            }
        return {
            "run_id": self.run_id,
            "module_version": self.module_version,
            "config_hash": self.config_hash,
            "region_rejected": self.region_rejected,
            "rejection_reason": self.rejection_reason,
            "detections": [d.to_dict() for d in self.detections],
            "difference": diff,
            "reference": ref,
            "alignment": asdict(self.alignment),
            "quality_summary": self.quality_summary,
        }