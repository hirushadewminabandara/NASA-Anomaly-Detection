"""HEALPix pixel computation (R9, section 4.4 partition column).

``healpix_nside64`` is the section 4.4 INT64 partition column
(``bucket(256, healpix_nside64)`` on the Iceberg table). nside and the
ring/nested ordering are pinned in config: the parent does not state the
ordering, so the scaffold pins ``ring`` (astropy_healpix's default) and
records the gap in TODO.md.
"""

from __future__ import annotations

import numpy as np
from astropy import units as u
from astropy_healpix import healpix_to_lonlat, lonlat_to_healpix


def healpix_pixel(ra_deg: float, dec_deg: float, nside: int, ordering: str = "ring") -> int:
    """HEALPix pixel index (int, section 4.4 INT64) for ICRS degrees.

    Raises ValueError for out-of-range dec, non-finite input or an
    unknown ordering. Poles are valid (dec = +/-90 maps into the polar
    caps); the boundary behaviour is tested in test_healpix.py.
    """
    ra = float(ra_deg)
    dec = float(dec_deg)
    if not np.isfinite(ra) or not np.isfinite(dec):
        raise ValueError(f"ra/dec must be finite, got ({ra_deg!r}, {dec_deg!r})")
    if not (-90.0 <= dec <= 90.0):
        raise ValueError(f"dec_deg must be within [-90, 90], got {dec_deg!r}")
    if ordering not in ("ring", "nested"):
        raise ValueError(f"ordering must be 'ring' or 'nested', got {ordering!r}")
    if int(nside) < 1:
        raise ValueError(f"nside must be >= 1, got {nside!r}")
    # astropy-healpix 2.x requires Quantity (or SkyCoord) lon/lat, not raw
    # floats (fix found by smoke test).
    return int(lonlat_to_healpix(ra * u.deg, dec * u.deg, int(nside), order=ordering))


def healpix_center(ipix: int, nside: int, ordering: str = "ring") -> tuple[float, float]:
    """Pixel center (ra_deg, dec_deg) - used by tests for containment
    checks and by provenance tooling."""
    lon, lat = healpix_to_lonlat(int(ipix), int(nside), order=ordering)
    return float(lon.deg), float(lat.deg)