"""Epoch propagation of catalog positions to the candidate epoch (parent 3.7).

Gaia reads ``ref_epoch`` from the catalog (DR4: J2017.5, DR3: J2016.0) rather
than inferring it. ``ref_epoch`` is a calendar year (J-epoch), converted to
MJD TDB as ``j2000_mjd + (epoch - 2000.0) * 365.25``.

Units: every covariance in this module is in arcsec^2 in the candidate-
centered tangent plane (xi = dRA * cos(dec_c), eta = dDec, both arcsec),
matching parent section 4.5 ``covariance_arcsec2``. Proper motions are
converted mas/yr -> arcsec/yr by dividing by 1000.

Propagation paths (parent 3.7): tangent plane within documented bounds,
3D space-motion fallback outside them. Thresholds (config
``epoch_propagation``) are PROVISIONAL scaffold design choices; parent 3.7
says "long baselines, high proper motion, near-polar positions, or
significant parallax" without numbers:

  baseline_years  > tangent_plane_max_baseline_years   (default 10.0)
  |dec|           > near_pole_abs_dec_deg              (default 80.0)
  |mu| * dt       > tangent_plane_max_shift_arcsec     (default 3600 = 1 deg)
  parallax        >= parallax_significant_mas AND
  parallax/sig    >= parallax_significant_sigma        (default 1 mas, 10 sigma)

Tangent plane: the catalog match is expressed as an offset (xi0, eta0) from
the candidate, advanced by (mu_alpha*, mu_delta) * dt, and re-absolutized.
The Jacobian of a pure translation is the identity, so the catalog
covariance transports unchanged except for the added proper-motion term
(diagonal PM errors; position/PM cross-covariance assumed null - TODO.md).
The cos(dec_cat)/cos(dec_c) factor is exact for the RA advance and is
applied; the residual tangent-plane rotation between catalog-centered and
candidate-centered frames is O(separation * tan(dec)) ~ 1e-5 for sub-
arcminute pairs and is documented as a scaffold approximation.

Missing proper motion stays null (never zero): the offset is held at the
catalog epoch and ``missing_pm_uncertainty_arcsec`` is added in quadrature
to both variances instead (method "stationary_inflated").

3D fallback: exact linear heliocentric Cartesian propagation re-projected
to the sphere (straight-line motion re-projects onto an accelerating
great-circle path, so perspective acceleration is included implicitly).
The numerical Jacobian is converted to arcsec-per-state-unit before the
covariance transport. Limitation (TODO.md): 3D needs a distance; when it
triggers without parallax/RV the scaffold degrades to the tangent plane
with method "tangent_plane_degraded" and the engine applies an extra
systematic-floor penalty. Observer/barycentric geometry is NOT applied
(heliocentric propagation only); a calibration-phase requirement.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from crossmatch.adapter_protocol import CandidatePosition, CatalogMatch, PositionCovariance
from crossmatch.likelihood import tangent_plane_separation_arcsec

ALGORITHM_VERSION = "crossmatch-epoch-0.2.0"

DAYS_PER_JULIAN_YEAR = 365.25
MAS_PER_ARCSEC = 1000.0  # 1 arcsec = 1000 mas
ARCSEC_PER_DEG = 3600.0
# pc per (km/s * yr)
KMS_TO_PC_PER_YR = 1.022712165051755e-6
# km/s per (mas/yr) at distance d: v_t = 4.74047 * mu / parallax_mas
VT_COEFF = 4.74047


@dataclass(frozen=True)
class EpochConfig:
    j2000_mjd: float = 51544.5
    tangent_plane_max_baseline_years: float = 10.0
    near_pole_abs_dec_deg: float = 80.0
    tangent_plane_max_shift_arcsec: float = 3600.0
    parallax_significant_mas: float = 1.0
    parallax_significant_sigma: float = 10.0
    missing_pm_uncertainty_arcsec: float = 0.1
    systematic_floor_arcsec: float = 0.001

    @classmethod
    def from_dict(cls, d: dict) -> "EpochConfig":
        return cls(
            j2000_mjd=float(d.get("j2000_mjd", 51544.5)),
            tangent_plane_max_baseline_years=float(d.get("tangent_plane_max_baseline_years", 10.0)),
            near_pole_abs_dec_deg=float(d.get("near_pole_abs_dec_deg", 80.0)),
            tangent_plane_max_shift_arcsec=float(d.get("tangent_plane_max_shift_arcsec", 3600.0)),
            parallax_significant_mas=float(d.get("parallax_significant_mas", 1.0)),
            parallax_significant_sigma=float(d.get("parallax_significant_sigma", 10.0)),
            missing_pm_uncertainty_arcsec=float(d.get("missing_pm_uncertainty_arcsec", 0.1)),
            systematic_floor_arcsec=float(d.get("systematic_floor_arcsec", 0.001)),
        )


@dataclass(frozen=True)
class PropagatedPosition:
    ra_deg: float
    dec_deg: float
    covariance: PositionCovariance
    epoch_mjd_tdb: float
    baseline_years: float
    method: str  # tangent_plane | space_motion_3d | stationary_inflated | as_is | tangent_plane_degraded
    pm_applied: bool
    original_ra_deg: float
    original_dec_deg: float
    original_epoch_mjd: float | None  # None when the record carries no ref_epoch
    degraded: bool = False
    algorithm_version: str = ALGORITHM_VERSION


def ref_epoch_to_mjd(ref_epoch_calendar_year: float, cfg: EpochConfig) -> float:
    """Convert a catalog reference epoch (calendar year, e.g. Gaia DR4 J2017.5)
    to MJD TDB. J-epochs are calendar years, so years-since-J2000 is
    (epoch - 2000.0); J2017.5 -> MJD ~57936.4 (2017 July)."""
    return cfg.j2000_mjd + (ref_epoch_calendar_year - 2000.0) * DAYS_PER_JULIAN_YEAR


def offset_to_absolute(
    candidate: CandidatePosition, xi_arcsec: float, eta_arcsec: float
) -> tuple[float, float]:
    """Inverse of the candidate-centered tangent plane (arcsec -> deg)."""
    cos_dec = math.cos(math.radians(candidate.dec_deg))
    if cos_dec <= 1e-8:
        raise ValueError("tangent plane at |dec| ~ 90 deg is not supported")
    ra = candidate.ra_deg + xi_arcsec / (ARCSEC_PER_DEG * cos_dec)
    dec = candidate.dec_deg + eta_arcsec / ARCSEC_PER_DEG
    return ra, dec


def should_use_3d(match: CatalogMatch, baseline_years: float, cfg: EpochConfig) -> tuple[bool, str]:
    """Return (use_3d, reason). Reasons are joined with '; ' when multiple fire."""
    reasons: list[str] = []
    if baseline_years > cfg.tangent_plane_max_baseline_years:
        reasons.append(f"baseline {baseline_years:.2f} yr > {cfg.tangent_plane_max_baseline_years}")
    if abs(match.dec_deg) > cfg.near_pole_abs_dec_deg:
        reasons.append(f"|dec| {abs(match.dec_deg):.2f} > {cfg.near_pole_abs_dec_deg}")
    if match.pmra_mas_yr is not None or match.pmdec_mas_yr is not None:
        mu_mas_yr = math.hypot(match.pmra_mas_yr or 0.0, match.pmdec_mas_yr or 0.0)
        shift_arcsec = mu_mas_yr / MAS_PER_ARCSEC * abs(baseline_years)
        if shift_arcsec > cfg.tangent_plane_max_shift_arcsec:
            reasons.append(
                f"pm shift {shift_arcsec:.0f}\" > {cfg.tangent_plane_max_shift_arcsec}"
            )
    if (
        match.parallax_mas is not None
        and match.parallax_mas >= cfg.parallax_significant_mas
        and match.parallax_err_mas not in (None, 0.0)
        and (match.parallax_mas / match.parallax_err_mas) >= cfg.parallax_significant_sigma
    ):
        reasons.append(
            f"significant parallax {match.parallax_mas} mas "
            f"({match.parallax_mas / match.parallax_err_mas:.1f} sigma)"
        )
    return (len(reasons) > 0), "; ".join(reasons)


def _hold_position_inflated(
    match: CatalogMatch,
    candidate: CandidatePosition,
    xi0: float,
    eta0: float,
    target_epoch_mjd: float,
    baseline_years: float,
    ref_mjd: float | None,
    cfg: EpochConfig,
) -> PropagatedPosition:
    """Missing proper motion: hold the offset, inflate both variances."""
    extra = cfg.missing_pm_uncertainty_arcsec ** 2
    cov = PositionCovariance(
        var_ra_arcsec2=match.position_covariance.var_ra_arcsec2 + extra,
        cov_ra_dec_arcsec2=match.position_covariance.cov_ra_dec_arcsec2,
        var_dec_arcsec2=match.position_covariance.var_dec_arcsec2 + extra,
    )
    ra_t, dec_t = offset_to_absolute(candidate, xi0, eta0)
    return PropagatedPosition(
        ra_deg=ra_t,
        dec_deg=dec_t,
        covariance=cov,
        epoch_mjd_tdb=target_epoch_mjd,
        baseline_years=baseline_years,
        method="stationary_inflated",
        pm_applied=False,
        original_ra_deg=match.ra_deg,
        original_dec_deg=match.dec_deg,
        original_epoch_mjd=ref_mjd,
    )


def propagate_tangent_plane(
    match: CatalogMatch,
    candidate: CandidatePosition,
    target_epoch_mjd: float,
    cfg: EpochConfig,
) -> PropagatedPosition:
    """Tangent-plane PM propagation in candidate-centered arcsec offset space.

    xi(t) = xi0 + mu_alpha* * dt / 1000 * cos(dec_c)/cos(dec_cat)
    eta(t) = eta0 + mu_delta * dt / 1000

    Covariance: catalog position covariance transports unchanged (translation
    Jacobian = identity; frame-rotation residual ~1e-5 documented), plus the
    diagonal PM transport term (pm_err_mas/1000 * dt)^2 in arcsec^2.
    """
    ref_mjd = ref_epoch_to_mjd(match.ref_epoch, cfg) if match.ref_epoch is not None else None
    dt_years = ((target_epoch_mjd - ref_mjd) / DAYS_PER_JULIAN_YEAR) if ref_mjd is not None else 0.0

    xi0, eta0 = tangent_plane_separation_arcsec(
        candidate.ra_deg, candidate.dec_deg, match.ra_deg, match.dec_deg
    )

    if match.pmra_mas_yr is None or match.pmdec_mas_yr is None:
        return _hold_position_inflated(
            match, candidate, xi0, eta0, target_epoch_mjd, dt_years, ref_mjd, cfg
        )

    cos_dec_c = math.cos(math.radians(candidate.dec_deg))
    cos_dec_cat = math.cos(math.radians(match.dec_deg))
    if cos_dec_cat <= 1e-8:
        raise ValueError("tangent-plane propagation at |dec| ~ 90 deg is not supported")
    ra_factor = cos_dec_c / cos_dec_cat

    dt_arcsec_per_mas = dt_years / MAS_PER_ARCSEC
    xi_t = xi0 + match.pmra_mas_yr * dt_arcsec_per_mas * ra_factor
    eta_t = eta0 + match.pmdec_mas_yr * dt_arcsec_per_mas

    var_xi = match.position_covariance.var_ra_arcsec2
    var_eta = match.position_covariance.var_dec_arcsec2
    if match.pmra_err_mas_yr is not None:
        var_xi += (match.pmra_err_mas_yr * dt_arcsec_per_mas * ra_factor) ** 2
    if match.pmdec_err_mas_yr is not None:
        var_eta += (match.pmdec_err_mas_yr * dt_arcsec_per_mas) ** 2

    cov_t = PositionCovariance(
        var_ra_arcsec2=var_xi,
        cov_ra_dec_arcsec2=match.position_covariance.cov_ra_dec_arcsec2,
        var_dec_arcsec2=var_eta,
    )
    ra_t, dec_t = offset_to_absolute(candidate, xi_t, eta_t)
    return PropagatedPosition(
        ra_deg=ra_t,
        dec_deg=dec_t,
        covariance=cov_t,
        epoch_mjd_tdb=target_epoch_mjd,
        baseline_years=dt_years,
        method="tangent_plane",
        pm_applied=True,
        original_ra_deg=match.ra_deg,
        original_dec_deg=match.dec_deg,
        original_epoch_mjd=ref_mjd,
    )


def _cartesian_state(
    match: CatalogMatch,
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """Heliocentric equatorial Cartesian state (pc, km/s). None without parallax/RV."""
    if match.parallax_mas is None or match.parallax_mas <= 0.0:
        return None
    if match.radial_velocity_kms is None:
        return None
    d_pc = 1000.0 / match.parallax_mas
    ra = math.radians(match.ra_deg)
    dec = math.radians(match.dec_deg)
    cos_d, sin_d = math.cos(dec), math.sin(dec)
    sin_a, cos_a = math.sin(ra), math.cos(ra)
    pos = (d_pc * cos_d * cos_a, d_pc * cos_d * sin_a, d_pc * sin_d)
    # Tangent velocities (km/s): v_t = 4.74047 * mu[mas/yr] / parallax[mas]
    mu_ra = match.pmra_mas_yr or 0.0
    mu_dec = match.pmdec_mas_yr or 0.0
    v_ra = VT_COEFF * mu_ra / match.parallax_mas
    v_dec = VT_COEFF * mu_dec / match.parallax_mas
    vr = match.radial_velocity_kms
    ea = (-sin_a, cos_a, 0.0)
    ed = (-cos_a * sin_d, -sin_a * sin_d, cos_d)
    er = (cos_a * cos_d, sin_a * cos_d, sin_d)
    vel = (
        v_ra * ea[0] + v_dec * ed[0] + vr * er[0],
        v_ra * ea[1] + v_dec * ed[1] + vr * er[1],
        v_ra * ea[2] + v_dec * ed[2] + vr * er[2],
    )
    return pos, vel


def _project_state(
    match: CatalogMatch, dt_years: float
) -> tuple[float, float] | None:
    """Linear 3D propagation for ``dt_years`` then re-projection to (ra, dec) deg."""
    state = _cartesian_state(match)
    if state is None:
        return None
    pos0, vel0 = state
    pos_t = tuple(pos0[i] + vel0[i] * dt_years * KMS_TO_PC_PER_YR for i in range(3))
    x, y, z = pos_t
    d_t = math.sqrt(x * x + y * y + z * z)
    if d_t <= 0.0:
        return None
    dec_t = math.degrees(math.asin(max(-1.0, min(1.0, z / d_t))))
    ra_t = math.degrees(math.atan2(y, x)) % 360.0
    return ra_t, dec_t


_STATE_FIELDS = ("ra_deg", "dec_deg", "pmra_mas_yr", "pmdec_mas_yr", "parallax_mas", "radial_velocity_kms")
_STATE_STEPS = (1e-6, 1e-6, 1e-3, 1e-3, 1e-4, 1e-4)  # deg, deg, mas/yr, mas/yr, mas, km/s


def _angle_diff_deg(a: float, b: float) -> float:
    """Signed shortest angular difference a-b in degrees, wrapped to (-180, 180]."""
    return (a - b + 180.0) % 360.0 - 180.0


def _perturb(match: CatalogMatch, index: int, h: float) -> CatalogMatch:
    name = _STATE_FIELDS[index]
    current = getattr(match, name)
    if current is None:
        current = 0.0
    return replace(match, **{name: current + h})


def propagate_3d(
    match: CatalogMatch,
    candidate: CandidatePosition,
    target_epoch_mjd: float,
    cfg: EpochConfig,
) -> PropagatedPosition | None:
    """Exact linear 3D Cartesian propagation; re-projection includes perspective
    acceleration implicitly. Returns None when the state cannot be built
    (no parallax or no RV).

    Covariance transport: numerical Jacobian of (ra_t, dec_t) w.r.t. the
    6-state [ra0, dec0, pmra*, pmdec, parallax, rv], converted to
    arcsec-per-state-unit (xi row carries the extra cos(dec_c) factor),
    applied to the diagonal scaffold covariance (position + PM + parallax +
    RV errors; cross terms null - TODO.md).
    """
    ref_mjd = ref_epoch_to_mjd(match.ref_epoch, cfg) if match.ref_epoch is not None else target_epoch_mjd
    dt_years = (target_epoch_mjd - ref_mjd) / DAYS_PER_JULIAN_YEAR
    base = _project_state(match, dt_years)
    if base is None:
        return None
    ra_t, dec_t = base

    cos_dec_c = math.cos(math.radians(candidate.dec_deg))
    # J_deg[c] = (d ra_t/d state_c, d dec_t/d state_c) in deg per state unit.
    j_deg: list[tuple[float, float]] = []
    for i, h in enumerate(_STATE_STEPS):
        proj = _project_state(_perturb(match, i, h), dt_years)
        if proj is None:
            j_deg.append((0.0, 0.0))
            continue
        j_deg.append((_angle_diff_deg(proj[0], base[0]) / h, (proj[1] - base[1]) / h))

    # Convert to arcsec per state unit: xi row gets cos(dec_c) * 3600.
    j_xi = [ARCSEC_PER_DEG * cos_dec_c * row[0] for row in j_deg]
    j_eta = [ARCSEC_PER_DEG * row[1] for row in j_deg]

    sig = [
        match.position_covariance.var_ra_arcsec2,
        match.position_covariance.var_dec_arcsec2,
        (match.pmra_err_mas_yr) ** 2 if match.pmra_err_mas_yr is not None else 0.0,
        (match.pmdec_err_mas_yr) ** 2 if match.pmdec_err_mas_yr is not None else 0.0,
        (match.parallax_err_mas) ** 2 if match.parallax_err_mas is not None else 0.0,
        (match.radial_velocity_err_kms) ** 2 if match.radial_velocity_err_kms is not None else 0.0,
    ]
    s_xi = sum(j_xi[c] * j_xi[c] * sig[c] for c in range(6))
    s_eta = sum(j_eta[c] * j_eta[c] * sig[c] for c in range(6))
    cov_t = PositionCovariance(
        var_ra_arcsec2=max(s_xi, 1e-24),
        cov_ra_dec_arcsec2=0.0,
        var_dec_arcsec2=max(s_eta, 1e-24),
    )
    return PropagatedPosition(
        ra_deg=ra_t,
        dec_deg=dec_t,
        covariance=cov_t,
        epoch_mjd_tdb=target_epoch_mjd,
        baseline_years=dt_years,
        method="space_motion_3d",
        pm_applied=True,
        original_ra_deg=match.ra_deg,
        original_dec_deg=match.dec_deg,
        original_epoch_mjd=ref_mjd,
    )


def propagate_to_epoch(
    match: CatalogMatch,
    candidate: CandidatePosition,
    target_epoch_mjd: float,
    cfg: EpochConfig,
) -> PropagatedPosition:
    """Propagate one catalog match to ``target_epoch_mjd``.

    Dispatch order (parent section 3.7):
      1. no ref_epoch      -> position as-is (method "as_is", covariance unchanged);
      2. missing PM        -> stationary_inflated;
      3. 3D triggers       -> space_motion_3d, degrading to tangent_plane_degraded
                              when parallax/RV are absent (engine applies the
                              extra systematic-floor penalty).
    """
    if match.ref_epoch is None:
        return PropagatedPosition(
            ra_deg=match.ra_deg,
            dec_deg=match.dec_deg,
            covariance=match.position_covariance,
            epoch_mjd_tdb=target_epoch_mjd,
            baseline_years=0.0,
            method="as_is",
            pm_applied=False,
            original_ra_deg=match.ra_deg,
            original_dec_deg=match.dec_deg,
            original_epoch_mjd=None,
        )
    ref_mjd = ref_epoch_to_mjd(match.ref_epoch, cfg)
    baseline_years = (target_epoch_mjd - ref_mjd) / DAYS_PER_JULIAN_YEAR
    if match.pmra_mas_yr is None or match.pmdec_mas_yr is None:
        return propagate_tangent_plane(match, candidate, target_epoch_mjd, cfg)
    use_3d, _reason = should_use_3d(match, abs(baseline_years), cfg)
    if use_3d:
        result = propagate_3d(match, candidate, target_epoch_mjd, cfg)
        if result is not None:
            return result
        # Degraded: 3D triggered but no distance/RV available.
        degraded = propagate_tangent_plane(match, candidate, target_epoch_mjd, cfg)
        return PropagatedPosition(
            ra_deg=degraded.ra_deg,
            dec_deg=degraded.dec_deg,
            covariance=degraded.covariance,
            epoch_mjd_tdb=degraded.epoch_mjd_tdb,
            baseline_years=degraded.baseline_years,
            method="tangent_plane_degraded",
            pm_applied=degraded.pm_applied,
            original_ra_deg=degraded.original_ra_deg,
            original_dec_deg=degraded.original_dec_deg,
            original_epoch_mjd=degraded.original_epoch_mjd,
            degraded=True,
        )
    return propagate_tangent_plane(match, candidate, target_epoch_mjd, cfg)