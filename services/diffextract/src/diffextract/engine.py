"""Pipeline orchestration: reference -> registration -> differencing ->
extraction -> photometry -> quality -> DetectionRecord (task Step 1.4).

The engine is pure in-memory (R11): it never writes to disk. Sky
positions, identities and provenance hashes come from identity.py /
healpix.py; every emitted DetectionRecord projects parent section 4.3
exactly (``to_avro_dict()``) plus the documented section 4.4 extension
block (``to_dict()``).

Region rejection (R2/R6): a structurally invalid science WCS, or a
registration offset too large to shift, rejects the region - no
detections are emitted and the outcome is recorded in
``ExtractionResult.region_rejected`` / ``rejection_reason``. A valid but
offset WCS proceeds with every detection flagged BAD_ASTROMETRY (status
downgraded per the configured policy, never upgraded).

Avro validation: when ``avsc_path`` is given, every emitted record is
round-tripped through fastavro against the vendored astra.detection.v1
schema before the result is returned (test_engine covers this; the CLI
does not pass a path - validation is a test/CI concern, keeping the CLI
fixture-free).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import numpy as np

from diffextract import differencing, extraction, healpix, identity, photometry, quality
from diffextract.config import DiffExtractConfig
from diffextract.models import (
    AlignmentReport,
    DetectionRecord,
    ExposureInput,
    ExtractionResult,
    PhotometryBlock,
    PositionCovariance,
    ReferenceProduct,
    RegistrationError,
    ShapeBlock,
)
from diffextract.reference_builder import build_reference
from diffextract.wcs_registration import align, pixel_scale_arcsec

#: MJD -> Unix days conversion offset for the section 4.4
#: observation_date column (documented; parent does not define it).
_MJD_TO_UNIX_DAYS = 40587


class DetectionValidationError(ValueError):
    """Raised when an emitted record fails Avro validation against the
    vendored astra.detection.v1 schema."""


def load_avsc_schema(avsc_path: str | Path) -> dict:
    path = Path(avsc_path)
    if not path.exists():
        raise DetectionValidationError(f"avsc schema not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DetectionValidationError(f"{path}: invalid JSON: {exc}") from exc


def _normalize_uuids(value):
    """Recursively render uuid.UUID as str (fastavro decodes
    logicalType:uuid fields back as UUID objects; the comparison must
    not flag that decoding as a schema violation)."""
    import uuid as _uuid

    if isinstance(value, _uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: _normalize_uuids(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_uuids(v) for v in value]
    return value


def validate_detection_record(record_dict: dict, schema: dict) -> None:
    """Round-trip one record through fastavro against the parsed schema.

    A successful write+read proves field presence, types, unions and
    enums exactly as the vendored astra.detection.v1.avsc declares -
    not a field-name dict check. The read-back comparison normalizes
    fastavro's documented UUID decoding (str -> uuid.UUID for
    logicalType:uuid fields) before equality.
    """
    import fastavro

    parsed = fastavro.parse_schema(schema)
    buf = io.BytesIO()
    fastavro.writer(buf, parsed, [record_dict])
    buf.seek(0)
    rows = list(fastavro.reader(buf, parsed))
    if len(rows) != 1:
        raise DetectionValidationError("fastavro round-trip returned wrong row count")
    if _normalize_uuids(rows[0]) != _normalize_uuids(record_dict):
        raise DetectionValidationError("fastavro round-trip mismatch against vendored avsc")


def _extension_block(config: DiffExtractConfig, epoch_mjd_tdb: float) -> dict[str, Any]:
    """Section 4.4 Parquet columns that section 4.3 does not carry.

    ``ingested_at_ms`` stays None: the ingestion timestamp is assigned
    by the ingestion pipeline, not by this module (TODO gap; the
    Parquet writer must populate it). ``observation_date`` = Unix days
    = MJD-TDB - 40587 (documented conversion).
    """
    return {
        "source_id": config.identity.source_id,
        "observation_date": int(epoch_mjd_tdb - _MJD_TO_UNIX_DAYS),
        "survey": config.engine.survey,
        "bandpass_version": config.engine.bandpass_version,
        "ingested_at_ms": None,
    }


def _rejected(
    *,
    run_id: str,
    config: DiffExtractConfig,
    reference: ReferenceProduct | None,
    reason: str,
    sci_valid: bool,
    ref_valid: bool,
) -> ExtractionResult:
    report = AlignmentReport(
        science_wcs_valid=sci_valid,
        reference_wcs_valid=ref_valid,
        input_offsets_pix=(0.0, 0.0),
        input_offsets_arcsec=(0.0, 0.0),
        residual_offset_pix=(0.0, 0.0),
        residual_offset_arcsec=0.0,
        bad_astrometry=True,
        shifted=False,
        reason=reason,
        algorithm_version=config.engine.registration_algorithm,
    )
    summary = {
        "region_rejected": True,
        "rejection_reason": reason,
        "n_detections": 0,
        "n_positive": 0,
        "n_negative": 0,
        "quality_flag_histogram": {},
    }
    return ExtractionResult(
        run_id=run_id,
        detections=(),
        difference=None,
        alignment=report,
        reference=reference,
        quality_summary=summary,
        config_hash=config.config_hash,
        module_version=config.engine.module_version,
        region_rejected=True,
        rejection_reason=reason,
    )


def run(
    science: ExposureInput,
    config: DiffExtractConfig,
    *,
    reference: ReferenceProduct | None = None,
    stack: list[ExposureInput] | None = None,
    avsc_path: str | Path | None = None,
) -> ExtractionResult:
    """Run the full pipeline for one science exposure.

    ``reference`` (prebuilt) or ``stack`` (exposures to build from) is
    required; a single-exposure reference goes through ``stack=[exp]``
    and carries the SINGLE_EPOCH_REFERENCE quality flag.
    """
    cfg = config

    # --- reference ---
    if reference is None:
        if not stack:
            raise ValueError("either a prebuilt reference or a non-empty stack is required")
        reference = build_reference(stack, cfg)
    if reference.wcs is None:
        raise ValueError("reference product has no WCS; cannot position detections")

    sci_sha = identity.science_sha256(science.data)
    ref_sha = identity.science_sha256(reference.data)
    exposure_ids = tuple(e.exposure_id for e in stack) if stack else (science.exposure_id,)
    run_id = identity.run_id(
        namespace_uuid=cfg.identity.namespace_uuid,
        config_hash=cfg.config_hash,
        science_sha256=sci_sha,
        exposure_ids=exposure_ids,
    )
    input_sha = identity.input_sha256(
        config_hash=cfg.config_hash,
        science_sha=sci_sha,
        reference_sha=ref_sha,
        exposure_id=science.exposure_id,
    )

    # --- registration (R2) ---
    sci_psf = (
        science.psf_sigma_pix if science.psf_sigma_pix is not None else cfg.psf.science_sigma_pix
    )
    try:
        aligned = align(science, reference.wcs, cfg)
    except RegistrationError as exc:
        return _rejected(
            run_id=run_id, config=cfg, reference=reference, reason=str(exc),
            sci_valid=False, ref_valid=reference.wcs is not None,
        )

    report = aligned.report
    if report.bad_astrometry and report.reason and "max_shift_pix" in report.reason:
        # Unshiftable offset: sky positions after such a shift would be
        # wrong -> reject the region rather than emit bad positions.
        return _rejected(
            run_id=run_id, config=cfg, reference=reference, reason=report.reason,
            sci_valid=report.science_wcs_valid, ref_valid=report.reference_wcs_valid,
        )

    # --- differencing (R3) ---
    diff = differencing.differ(aligned, sci_psf, reference, cfg)

    # --- extraction (R4) ---
    candidates, sn = extraction.extract(diff, cfg)

    # --- photometry + quality + records (R5/R6, section 4.3/4.4) ---
    assert diff.wcs is not None  # reference.wcs checked above; differ propagates it
    scale = pixel_scale_arcsec(diff.wcs)
    floor = cfg.quality.systematic_floor_arcsec

    detections: list[DetectionRecord] = []
    for i, cand in enumerate(candidates):
        flags = quality.evaluate(
            cand, science.data, reference.data, sci_psf, reference.psf_sigma_pix, cfg,
            bad_astrometry=report.bad_astrometry,
        )
        photo = photometry.measure(cand, diff, sn, cfg, quality_flags=flags)

        native = identity.native_detection_id(science.exposure_id, i)
        det_id = identity.detection_id(
            namespace_uuid=cfg.identity.namespace_uuid,
            source_id=cfg.identity.source_id,
            source_product_id=cfg.identity.source_product_id,
            native_detection_id=native,
            normalization_version=cfg.identity.normalization_version,
        )
        ev_id = identity.event_id(
            namespace_uuid=cfg.identity.namespace_uuid,
            source_product_id=cfg.identity.source_product_id,
            native_detection_id=native,
            detection_id_value=det_id,
        )
        hp = healpix.healpix_pixel(cand.ra_deg, cand.dec_deg, cfg.healpix.nside, cfg.healpix.ordering)

        cov_xx, cov_xy, cov_yy = cand.covariance_pix2
        pos_cov = PositionCovariance(
            cov_alpha_star_arcsec2=cov_xx * scale ** 2,
            cov_alpha_delta_arcsec2=cov_xy * scale ** 2,
            cov_delta_arcsec2=cov_yy * scale ** 2,
            systematic_floor_arcsec=floor,
        )
        phot_block = PhotometryBlock(
            method=photo.method.value,
            filter_id=cfg.engine.filter_id,
            flux_njy=photo.flux_njy,
            flux_error_njy=photo.flux_error_njy,
            mag_ab=photo.mag_ab,
            mag_error_ab=photo.mag_error_ab,
            snr=photo.snr,
            is_upper_limit=photo.is_upper_limit,
            limiting_flux_njy_5sigma=photo.limiting_flux_njy_5sigma,
            measurement_status=photo.measurement_status.value,
        )
        shape_block = ShapeBlock(
            a_arcsec=photo.shape_a_arcsec,
            b_arcsec=photo.shape_b_arcsec,
            theta_deg=photo.shape_theta_deg,
            kron_radius_arcsec=photo.kron_radius_arcsec,
            r90_arcsec=photo.r90_arcsec,
            trail_length_arcsec=photo.trail_length_arcsec,
        )
        detections.append(DetectionRecord(
            detection_id=det_id,
            event_id=ev_id,
            object_id=None,  # association is the downstream module's job
            source_product_id=cfg.identity.source_product_id,
            native_detection_id=native,
            ra_icrs_deg=cand.ra_deg,
            dec_icrs_deg=cand.dec_deg,
            healpix_nside64=hp,
            epoch_mjd_tdb=float(science.mjd_tdb),
            position_covariance=pos_cov,
            photometry=phot_block,
            shape=shape_block,
            quality_flags=flags.active(),
            # Placeholders: Phase 2 has no object storage (TODO gap).
            features_uri=f"memory://diffextract/{run_id}/features/{native}",
            run_manifest_uri=f"memory://diffextract/{run_id}/manifest",
            input_sha256=input_sha,
            extension=_extension_block(cfg, science.mjd_tdb),
        ))

    # --- optional Avro validation against the vendored schema ---
    if avsc_path is not None:
        schema = load_avsc_schema(avsc_path)
        for rec in detections:
            validate_detection_record(rec.to_avro_dict(), schema)

    # --- quality summary ---
    flag_hist: dict[str, int] = {}
    for rec in detections:
        for f in rec.quality_flags:
            flag_hist[f] = flag_hist.get(f, 0) + 1
    limiting = [
        rec.photometry.limiting_flux_njy_5sigma
        for rec in detections
        if rec.photometry.limiting_flux_njy_5sigma is not None
    ]
    summary = {
        "region_rejected": False,
        "rejection_reason": None,
        "n_detections": len(detections),
        "n_positive": sum(1 for c in candidates if c.polarity > 0),
        "n_negative": sum(1 for c in candidates if c.polarity < 0),
        "quality_flag_histogram": flag_hist,
        "limiting_flux_njy_5sigma_min": min(limiting) if limiting else None,
        "limiting_flux_njy_5sigma_max": max(limiting) if limiting else None,
        "reference_epochs": [float(e) for e in reference.epochs],
        "reference_contamination_flags": list(reference.contamination_flags),
        "reference_quality_flags": list(reference.quality_flags),
    }
    return ExtractionResult(
        run_id=run_id,
        detections=tuple(detections),
        difference=diff,
        alignment=report,
        reference=reference,
        quality_summary=summary,
        config_hash=cfg.config_hash,
        module_version=cfg.engine.module_version,
        region_rejected=False,
        rejection_reason=None,
    )
