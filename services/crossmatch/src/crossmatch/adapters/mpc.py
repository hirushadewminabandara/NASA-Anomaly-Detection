"""MPC adapter (parent section 3.7 catalog table).

Solar-system / moving-object screen. Two Phase 1 specifics:

  * Aperture (parent section 3.7):
        r = clip(5*sqrt(sig_ast^2 + sig_eph_sky^2) + sig_rate*dt, 5, 300)
    where sig_ast is the candidate's astrometric uncertainty (root-mean of
    the position covariance diagonals), sig_eph_sky is the ephemeris sky
    sigma (config default; a fixture may supply a per-object value through
    ``extra.ephemeris.sky_sigma_arcsec``), and sig_rate*dt is the motion
    term. Phase 1 candidate records carry a single epoch, so dt = 0 and the
    motion term vanishes; the scaffold records this in TODO.md until the
    exposure-interval field exists upstream.

  * Screen states (parent section 3.7 condition 5): the engine maps a
    terminal MPC result with a KNOWN_SOLAR_SYSTEM_OBJECT match to
    POSSIBLE_MOVING_OBJECT, a terminal clear result to SCREENED_CLEAR, and
    QUERY_FAILED / NOT_QUERIED / STALE_SNAPSHOT to SCREENING_UNAVAILABLE.
"""

from __future__ import annotations

import math
from typing import Any

from crossmatch.adapters import FixtureCatalogAdapter
from crossmatch.adapter_protocol import CandidatePosition, QueryConstraints


class MpcAdapter(FixtureCatalogAdapter):
    catalog = "mpc"
    display_name = "MPC"

    def search_radius_arcsec(self, position: CandidatePosition, constraints: QueryConstraints) -> float:
        """Parent section 3.7 MPC aperture with dt = 0 (single-epoch candidates)."""
        var_ra = position.covariance.var_ra_arcsec2
        var_dec = position.covariance.var_dec_arcsec2
        sig_ast = math.sqrt(max(0.0, (var_ra + var_dec) / 2.0))
        sig_eph = self._cfg.ephemeris_sky_sigma_arcsec
        # sig_rate * dt term: dt = 0 for single-epoch Phase 1 candidates (TODO.md).
        radius = 5.0 * math.sqrt(sig_ast * sig_ast + sig_eph * sig_eph)
        radius = max(self._cfg.aperture_min_arcsec, min(self._cfg.aperture_max_arcsec, radius))
        return radius