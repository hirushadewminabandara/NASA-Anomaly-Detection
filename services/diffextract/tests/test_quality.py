"""Quality flags and the downgrade-only status policy (R6)."""

from __future__ import annotations

import numpy as np
import pytest

from diffextract import quality
from diffextract.engine import run
from diffextract.models import Candidate, MeasurementStatus, QualityFlags


def _candidate(shape=(128, 128), x=64.0, y=64.0, radius=2.0):
    return Candidate(
        x_pix=x, y_pix=y, ra_deg=150.0, dec_deg=2.0, polarity=+1, snr=10.0,
        segment_label=1, segment_mask=quality.disk_mask(shape, x, y, radius),
        covariance_pix2=(1.0, 0.0, 1.0),
    )


def test_saturation_flag_and_status(config):
    sci = np.full((128, 128), 100.0)
    sci[64, 64] = 60000.0  # saturated core inside the region
    flags = quality.evaluate(_candidate(), sci, None, 2.0, 2.0, config)
    assert flags.saturated is True
    status, reason = quality.apply_policy(flags, MeasurementStatus.MEASURED, config)
    assert status is MeasurementStatus.SATURATED
    assert "SATURATED" in reason


def test_saturation_from_reference_also_flags(config):
    ref = np.full((128, 128), 100.0)
    ref[64, 65] = 60000.0  # saturated reference contaminates the difference
    flags = quality.evaluate(_candidate(), np.full((128, 128), 100.0), ref, 2.0, 2.0, config)
    assert flags.saturated is True


def test_bad_astrometry_maps_to_unavailable(config):
    flags = QualityFlags(bad_astrometry=True)
    status, reason = quality.apply_policy(flags, MeasurementStatus.MEASURED, config)
    assert status is MeasurementStatus.UNAVAILABLE
    assert "BAD_ASTROMETRY" in reason


def test_psf_mismatch_checks(config):
    assert quality.check_psf_mismatch(3.0, 2.0, config) is True   # 1.50 > 1.25
    assert quality.check_psf_mismatch(2.2, 2.0, config) is False  # 1.10 in bounds
    assert quality.check_psf_mismatch(1.7, 2.0, config) is False  # 0.85 in bounds
    assert quality.check_psf_mismatch(1.0, 2.0, config) is True   # 0.50 < 0.80
    assert quality.check_psf_mismatch(2.0, 0.0, config) is True   # degenerate ref
    flags = quality.evaluate(_candidate(), None, None, 3.0, 2.0, config)
    assert flags.psf_mismatch is True


def test_persistence_and_ghost_mask_stubs(config):
    cand = _candidate()
    pm = np.zeros((128, 128), dtype=bool)
    pm[64, 64] = True
    gm = np.zeros((128, 128), dtype=bool)
    flags = quality.evaluate(_candidate(), None, None, 2.0, 2.0, config,
                             persistence_mask=pm, ghost_mask=gm)
    assert flags.persistence is True
    assert flags.ghost is False
    flags2 = quality.evaluate(_candidate(), None, None, 2.0, 2.0, config)
    assert flags2.persistence is False and flags2.ghost is False


def test_policy_never_upgrades(config):
    # No flags: status stays as-is.
    status, reason = quality.apply_policy(QualityFlags(), MeasurementStatus.SATURATED, config)
    assert status is MeasurementStatus.SATURATED
    assert reason is None
    # A weaker flag cannot outrank a stronger base status.
    status, _ = quality.apply_policy(QualityFlags(saturated=True),
                                     MeasurementStatus.UNAVAILABLE, config)
    assert status is MeasurementStatus.UNAVAILABLE


def test_strongest_flag_wins(config):
    flags = QualityFlags(saturated=True, bad_astrometry=True)
    status, reason = quality.apply_policy(flags, MeasurementStatus.MEASURED, config)
    assert status is MeasurementStatus.UNAVAILABLE  # rank 4 > SATURATED rank 3
    assert "BAD_ASTROMETRY" in reason


def test_active_flag_names():
    flags = QualityFlags(saturated=True, ghost=True)
    assert flags.active() == ("SATURATED", "GHOST")
    assert QualityFlags().active() == ()


def test_saturated_fixture_detection_status(config, stack, saturated_exposure):
    result = run(saturated_exposure, config, stack=stack)
    assert not result.region_rejected
    assert len(result.detections) >= 1
    rec = result.detections[0]
    assert "SATURATED" in rec.quality_flags
    assert rec.photometry.measurement_status == "SATURATED"
    assert rec.photometry.measurement_status != "MEASURED"
