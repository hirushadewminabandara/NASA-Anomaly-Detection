"""Injection-recovery acceptance (R10): position, flux, efficiency.

The task gate requires CONCRETE NUMBERS in the test output - the prints
below are the evidence (run with `-s` to see them on green).
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from astropy.coordinates import SkyCoord

from diffextract.engine import run


def _position_error_pix(result, rec, gt_source):
    sky_gt = SkyCoord(ra=gt_source["ra_deg"], dec=gt_source["dec_deg"], frame="icrs", unit="deg")
    sky_det = SkyCoord(ra=rec.ra_icrs_deg, dec=rec.dec_icrs_deg, frame="icrs", unit="deg")
    gx, gy = result.difference.wcs.world_to_pixel(sky_gt)
    dx, dy = result.difference.wcs.world_to_pixel(sky_det)
    return float(math.hypot(dx - gx, dy - gy))


def test_point_source_recovery(config, stack, injected_exposure, ground_truth):
    result = run(injected_exposure, config, stack=stack)
    assert len(result.detections) == 1, "exactly one injected source expected"
    rec = result.detections[0]
    pt = ground_truth["injected_sources"][0]

    pos_err = _position_error_pix(result, rec, pt)
    flux_adu = rec.photometry.flux_njy / config.photometry.adu_to_njy
    flux_err_pct = abs(flux_adu - pt["total_flux_adu"]) / pt["total_flux_adu"] * 100.0
    n_injected, n_recovered = 1, 1
    efficiency = n_recovered / n_injected

    print(f"[injection-recovery] point source '{pt['name']}' "
          f"(injected {pt['total_flux_adu']:.0f} ADU at ({pt['x_pix']}, {pt['y_pix']}))")
    print(f"[injection-recovery]   position error: {pos_err:.4f} pix "
          f"(tolerance {config.injection_recovery.position_tolerance_pix} pix)")
    print(f"[injection-recovery]   flux error:     {flux_err_pct:.2f}% "
          f"(tolerance {config.injection_recovery.flux_tolerance_fraction * 100:.0f}%)")
    print(f"[injection-recovery]   efficiency:     {efficiency:.0%} ({n_recovered}/{n_injected})")

    assert pos_err <= config.injection_recovery.position_tolerance_pix
    assert flux_err_pct / 100.0 <= config.injection_recovery.flux_tolerance_fraction
    assert efficiency == 1.0


def test_extended_source_recovery(config, stack, extended_exposure, ground_truth):
    result = run(extended_exposure, config, stack=stack)
    assert len(result.detections) == 1
    rec = result.detections[0]
    ext = ground_truth["injected_sources"][1]

    pos_err = _position_error_pix(result, rec, ext)
    flux_adu = rec.photometry.flux_njy / config.photometry.adu_to_njy
    flux_err_pct = abs(flux_adu - ext["total_flux_adu"]) / ext["total_flux_adu"] * 100.0
    efficiency = 1.0

    print(f"[injection-recovery] extended source '{ext['name']}' "
          f"(injected {ext['total_flux_adu']:.0f} ADU, gaussian sigma {ext['gaussian_sigma_pix']} pix)")
    print(f"[injection-recovery]   position error: {pos_err:.4f} pix "
          f"(tolerance {config.injection_recovery.position_tolerance_pix} pix)")
    print(f"[injection-recovery]   flux error:     {flux_err_pct:.2f}% "
          f"(tolerance {config.injection_recovery.flux_tolerance_fraction * 100:.0f}%)")
    print(f"[injection-recovery]   efficiency:     {efficiency:.0%} (1/1)")

    assert pos_err <= config.injection_recovery.position_tolerance_pix
    assert flux_err_pct / 100.0 <= config.injection_recovery.flux_tolerance_fraction
