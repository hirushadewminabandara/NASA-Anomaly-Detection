"""ASTRA image differencing + source extraction (Phase 2 scaffold).

Public API re-exports. See README.md for scope, simplifications and
TODO.md for the categorized parent-schema gaps.
"""

from diffextract.config import ConfigValidationError, DiffExtractConfig
from diffextract.engine import DetectionValidationError, run, validate_detection_record
from diffextract.healpix import healpix_center, healpix_pixel
from diffextract.identity import (
    CanonicalizationError,
    canonical_json,
    canonical_sha256,
    detection_id,
    event_id,
    input_sha256,
    native_detection_id,
    run_id,
    science_sha256,
)
from diffextract.models import (
    AlignmentReport,
    Candidate,
    DetectionRecord,
    DifferenceProduct,
    ExposureInput,
    ExtractionResult,
    ForcedResult,
    MeasurementStatus,
    PhotometryBlock,
    PhotometryMethod,
    PhotometryResult,
    PositionCovariance,
    QualityFlags,
    ReferenceProduct,
    RegistrationError,
    ShapeBlock,
)
from diffextract.wcs_registration import AlignedScience, align, build_wcs, validate_wcs

__version__ = "0.1.0"

__all__ = [
    "AlignedScience",
    "AlignmentReport",
    "Candidate",
    "CanonicalizationError",
    "ConfigValidationError",
    "DetectionRecord",
    "DetectionValidationError",
    "DifferenceProduct",
    "DiffExtractConfig",
    "ExposureInput",
    "ExtractionResult",
    "ForcedResult",
    "MeasurementStatus",
    "PhotometryBlock",
    "PhotometryMethod",
    "PhotometryResult",
    "PositionCovariance",
    "QualityFlags",
    "ReferenceProduct",
    "RegistrationError",
    "ShapeBlock",
    "align",
    "build_wcs",
    "canonical_json",
    "canonical_sha256",
    "detection_id",
    "event_id",
    "healpix_center",
    "healpix_pixel",
    "input_sha256",
    "native_detection_id",
    "run",
    "run_id",
    "science_sha256",
    "validate_detection_record",
    "validate_wcs",
    "__version__",
]
