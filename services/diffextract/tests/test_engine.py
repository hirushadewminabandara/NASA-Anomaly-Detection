"""Engine orchestration: the full pipeline + Avro validation gate.

The Avro gate below is a REAL fastavro.parse_schema round-trip against
the vendored astra.detection.v1.avsc - not a field-name dict check
(explicit task requirement).
"""

from __future__ import annotations

import io
import json
import math
import uuid

import fastavro
import numpy as np
import pytest
from astropy.coordinates import SkyCoord

from diffextract.engine import run, validate_detection_record
from diffextract.healpix import healpix_pixel


def _pipeline_diff(exposure, config, stack):
    """reference -> registration -> differencing for one exposure."""
    from diffextract import differencing
    from diffextract.reference_builder import build_reference
    from diffextract.wcs_registration import align

    ref = build_reference(stack, config)
    aligned = align(exposure, ref.wcs, config)
    psf = exposure.psf_sigma_pix or config.psf.science_sigma_pix
    return differencing.differ(aligned, psf, ref, config)


def _gauss(shape, x0, y0, total, sigma):
    import numpy as np

    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
    return (total / (2 * np.pi * sigma ** 2)) * np.exp(
        -(((xx - x0) ** 2 + (yy - y0) ** 2) / (2.0 * sigma ** 2))
    )



def _pixel_of(result, ra_deg, dec_deg):
    sky = SkyCoord(ra=ra_deg, dec=dec_deg, frame="icrs", unit="deg")
    x, y = result.difference.wcs.world_to_pixel(sky)
    return float(x), float(y)


def _norm(v):
    """Normalize fastavro's UUID decoding for comparison."""
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    return v


def test_clean_no_detections(config, stack, clean_exposure):
    result = run(clean_exposure, config, stack=stack)
    assert result.region_rejected is False
    assert result.detections == ()
    assert result.quality_summary["n_detections"] == 0


def test_injected_exactly_one_detection_at_position(config, stack, injected_exposure, ground_truth):
    result = run(injected_exposure, config, stack=stack)
    assert not result.region_rejected
    assert len(result.detections) == 1
    rec = result.detections[0]
    pt = ground_truth["injected_sources"][0]
    gx, gy = _pixel_of(result, pt["ra_deg"], pt["dec_deg"])
    dx, dy = _pixel_of(result, rec.ra_icrs_deg, rec.dec_icrs_deg)
    assert math.hypot(dx - gx, dy - gy) <= 1.0
    assert rec.photometry.method == "KRON"
    assert rec.photometry.measurement_status == "MEASURED"
    assert rec.quality_flags == ()
    assert rec.object_id is None  # association is downstream's job


def test_extended_detected_with_expected_kron(config, stack, extended_exposure, ground_truth):
    result = run(extended_exposure, config, stack=stack)
    assert len(result.detections) == 1
    rec = result.detections[0]
    ext = ground_truth["injected_sources"][1]
    gx, gy = _pixel_of(result, ext["ra_deg"], ext["dec_deg"])
    dx, dy = _pixel_of(result, rec.ra_icrs_deg, rec.dec_icrs_deg)
    assert math.hypot(dx - gx, dy - gy) <= 1.0
    # Measured 0.181 arcsec; the 5-sigma-contour segment truncates the
    # sigma=5 profile and biases the Kron moment low (documented band).
    assert rec.shape.kron_radius_arcsec is not None
    assert 0.10 <= rec.shape.kron_radius_arcsec <= 0.30
    expected_njy = ext["total_flux_adu"] * config.photometry.adu_to_njy
    assert rec.photometry.flux_njy == pytest.approx(expected_njy, rel=0.10)


def test_saturated_detection_flagged(config, stack, saturated_exposure):
    result = run(saturated_exposure, config, stack=stack)
    assert len(result.detections) >= 1
    rec = result.detections[0]
    assert "SATURATED" in rec.quality_flags
    assert rec.photometry.measurement_status == "SATURATED"


def test_bad_wcs_region_rejected(config, stack, bad_wcs_exposure):
    result = run(bad_wcs_exposure, config, stack=stack)
    assert result.region_rejected is True
    assert result.detections == ()
    assert result.difference is None
    assert "WCS" in (result.rejection_reason or "")
    assert result.alignment.bad_astrometry is True
    assert result.quality_summary["region_rejected"] is True


def test_every_record_validates_against_vendored_avsc(config, stack, injected_exposure, avsc_schema):
    """REAL fastavro round-trip gate (task requirement)."""
    result = run(injected_exposure, config, stack=stack)
    assert result.detections
    parsed = fastavro.parse_schema(avsc_schema)
    for rec in result.detections:
        d = rec.to_avro_dict()
        buf = io.BytesIO()
        fastavro.writer(buf, parsed, [d])
        buf.seek(0)
        rows = list(fastavro.reader(buf, parsed))
        assert len(rows) == 1
        assert _norm(rows[0]) == _norm(d)
        # The engine's own validator must agree.
        validate_detection_record(d, avsc_schema)


def test_positive_and_negative_detections(config, stack, injected_exposure, synthetic_from):
    data = injected_exposure.data - _gauss(injected_exposure.data.shape, 15.0, 20.0, 4000.0, 2.0)
    exp = synthetic_from(data, exposure_id="pn-engine")
    result = run(exp, config, stack=stack)
    s = result.quality_summary
    assert s["n_positive"] >= 1
    assert s["n_negative"] >= 1
    assert s["n_detections"] == s["n_positive"] + s["n_negative"]


def test_determinism(config, stack, injected_exposure):
    r1 = run(injected_exposure, config, stack=stack)
    r2 = run(injected_exposure, config, stack=stack)
    assert r1.run_id == r2.run_id
    assert r1.config_hash == r2.config_hash
    assert [d.detection_id for d in r1.detections] == [d.detection_id for d in r2.detections]
    assert [d.native_detection_id for d in r1.detections] == [d.native_detection_id for d in r2.detections]
    assert [d.event_id for d in r1.detections] == [d.event_id for d in r2.detections]


def test_extension_block_fields(config, stack, injected_exposure):
    result = run(injected_exposure, config, stack=stack)
    ext = dict(result.detections[0].extension)
    assert ext["source_id"] == config.identity.source_id == "diffextract-scaffold"
    # observation_date = Unix days = MJD-TDB - 40587 (documented).
    assert ext["observation_date"] == int(61010.0 - 40587) == 20423
    assert ext["survey"] == "ROMAN-SIM"
    assert ext["bandpass_version"] == "roman-sim-1"
    # ingested_at_ms is assigned by the ingestion pipeline, not here.
    assert ext["ingested_at_ms"] is None


def test_healpix_matches_module(config, stack, injected_exposure):
    result = run(injected_exposure, config, stack=stack)
    rec = result.detections[0]
    assert rec.healpix_nside64 == healpix_pixel(
        rec.ra_icrs_deg, rec.dec_icrs_deg, config.healpix.nside, config.healpix.ordering
    )
    assert 0 <= rec.healpix_nside64 < 12 * config.healpix.nside ** 2


def test_native_detection_id_format(config, stack, injected_exposure):
    result = run(injected_exposure, config, stack=stack)
    rec = result.detections[0]
    assert rec.native_detection_id == f"diffextract-{injected_exposure.exposure_id}-00000"
    assert rec.source_product_id == config.identity.source_product_id
    assert rec.epoch_mjd_tdb == injected_exposure.mjd_tdb
    # features/run_manifest URIs are documented memory:// placeholders.
    assert rec.features_uri.startswith(f"memory://diffextract/{result.run_id}/features/")
    assert rec.run_manifest_uri == f"memory://diffextract/{result.run_id}/manifest"


def test_to_dict_is_json_safe(config, stack, injected_exposure):
    result = run(injected_exposure, config, stack=stack)
    payload = json.loads(json.dumps(result.to_dict()))
    assert payload["region_rejected"] is False
    assert len(payload["detections"]) == 1
    det = payload["detections"][0]
    assert "extension" in det
    assert "position_covariance" in det and "photometry" in det and "shape" in det
    assert payload["alignment"]["bad_astrometry"] is False
    assert payload["difference"]["sign"] == "science_minus_reference"
    assert payload["reference"]["n_exposures"] == 5
    # No pixel arrays are serialized (R11).
    assert "data" not in json.dumps(payload)


def test_single_exposure_reference_flag(config, clean_exposure, stack):
    result = run(clean_exposure, config, stack=[stack[0]])
    assert "SINGLE_EPOCH_REFERENCE" in result.reference.quality_flags
    assert result.reference.n_exposures == 1


def test_missing_reference_raises(config, injected_exposure):
    with pytest.raises(ValueError, match="reference"):
        run(injected_exposure, config)
