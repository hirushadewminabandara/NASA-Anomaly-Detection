"""HEALPix pixel computation (R9 / section 4.4 partition column)."""

from __future__ import annotations

import pytest

from diffextract.healpix import healpix_center, healpix_pixel

NSIDE = 64
NPOLAR = 12 * NSIDE * NSIDE


def test_known_vector_ring():
    # Verified against astropy-healpix 2.0.1 directly (prior-session probe).
    assert healpix_pixel(150.1, 2.3, NSIDE, "ring") == 23530


def test_nested_ordering_differs_and_known():
    assert healpix_pixel(150.1, 2.3, NSIDE, "nested") == 27258
    assert healpix_pixel(150.1, 2.3, NSIDE, "nested") != healpix_pixel(150.1, 2.3, NSIDE, "ring")


def test_north_pole():
    ipix = healpix_pixel(0.0, 90.0, NSIDE)
    assert ipix == 0
    assert ipix < NPOLAR


def test_south_pole():
    ipix = healpix_pixel(0.0, -90.0, NSIDE)
    assert ipix == 49148
    assert ipix < NPOLAR


def test_dec_out_of_range_raises():
    with pytest.raises(ValueError):
        healpix_pixel(0.0, 90.5, NSIDE)
    with pytest.raises(ValueError):
        healpix_pixel(0.0, -90.5, NSIDE)


def test_nan_raises():
    with pytest.raises(ValueError):
        healpix_pixel(float("nan"), 0.0, NSIDE)
    with pytest.raises(ValueError):
        healpix_pixel(0.0, float("inf"), NSIDE)


def test_invalid_ordering_raises():
    with pytest.raises(ValueError):
        healpix_pixel(0.0, 0.0, NSIDE, "zebra")


def test_invalid_nside_raises():
    with pytest.raises(ValueError):
        healpix_pixel(0.0, 0.0, 0)


def test_returns_python_int_in_range():
    for ra, dec in [(0.0, 0.0), (150.1, 2.3), (359.999, -89.999), (0.0, 45.0)]:
        ipix = healpix_pixel(ra, dec, NSIDE)
        assert isinstance(ipix, int)
        assert 0 <= ipix < NPOLAR


def test_center_roundtrip():
    # The pixel center must map back into the same pixel.
    for ra, dec in [(150.1, 2.3), (0.0, 0.0), (10.0, -30.0)]:
        ipix = healpix_pixel(ra, dec, NSIDE)
        cra, cdec = healpix_center(ipix, NSIDE)
        assert healpix_pixel(cra, cdec, NSIDE) == ipix
