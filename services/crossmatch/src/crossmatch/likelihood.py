"""Positional likelihood and many-way posterior (parent section 3.7).

f(r) = exp(-0.5 r^T S^-1 r) / (2 pi sqrt(|S|)),  r = (xi, eta) in arcsec,
S = combined candidate + propagated catalog covariance + systematic floor
in arcsec^2.

The likelihood ratio for a match hypothesis is LR = f(r) * (q/n), where q is
the true-counterpart feature density and n the local background density.
Parent section 3.7 requires q/n to be calibrated per sky/depth/class; the
scaffold uses a provisional constant per catalog (requirement R4 allows
simplifying q and n). See README.md and TODO.md.

The many-way posterior keeps the full match set (parent section 3.7:
"many-to-many associations remain as a full set, and downstream marginalizes
over them"):

    P(H_j | D) = pi_j * LR_j / (pi_0 + sum_k pi_k * LR_k)

with H_0 = NO_COUNTERPART. Posterior sums to 1 by construction.
"""

from __future__ import annotations

import math

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    Hypothesis,
    PositionCovariance,
)

ALGORITHM_VERSION = "crossmatch-likelihood-0.1.0"


def sigmoid(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def logit(p: float) -> float:
    if not 0.0 < p < 1.0:
        raise ValueError(f"logit requires p in (0, 1), got {p}")
    return math.log(p / (1.0 - p))


def covariance_sum(a: PositionCovariance, b: PositionCovariance) -> PositionCovariance:
    return PositionCovariance(
        a.var_ra_arcsec2 + b.var_ra_arcsec2,
        a.cov_ra_dec_arcsec2 + b.cov_ra_dec_arcsec2,
        a.var_dec_arcsec2 + b.var_dec_arcsec2,
    )


def _invert_2x2(m: tuple[tuple[float, float], tuple[float, float]]) -> tuple[tuple[float, float], tuple[float, float]]:
    det = m[0][0] * m[1][1] - m[0][1] * m[1][0]
    if det <= 0.0:
        raise ValueError(f"covariance matrix is not positive definite (det={det})")
    return (
        (m[1][1] / det, -m[0][1] / det),
        (-m[1][0] / det, m[0][0] / det),
    )


def tangent_plane_separation_arcsec(
    ra1_deg: float, dec1_deg: float, ra2_deg: float, dec2_deg: float
) -> tuple[float, float]:
    """(xi, eta) in arcsec: gnomonic-style local offset of point 2 from point 1.

    xi = (ra2 - ra1) * cos(dec1), eta = dec2 - dec1. Adequate for the
    sub-arcminute separations of interest; used for aperture filtering and
    the positional likelihood.
    """
    xi = (ra2_deg - ra1_deg) * math.cos(math.radians(dec1_deg)) * 3600.0
    eta = (dec2_deg - dec1_deg) * 3600.0
    return xi, eta


def positional_pdf(
    xi_arcsec: float,
    eta_arcsec: float,
    cov: PositionCovariance,
) -> float:
    """bivariate normal positional pdf evaluated at offset (xi, eta), arcsec units."""
    m = cov.as_matrix()
    inv = _invert_2x2(m)
    quad = (
        xi_arcsec * xi_arcsec * inv[0][0]
        + 2.0 * xi_arcsec * eta_arcsec * inv[0][1]
        + eta_arcsec * eta_arcsec * inv[1][1]
    )
    det = cov.determinant()
    if det <= 0.0:
        raise ValueError(f"covariance determinant must be positive, got {det}")
    return math.exp(-0.5 * quad) / (2.0 * math.pi * math.sqrt(det))


def match_separation_arcsec(
    candidate: CandidatePosition, match_ra_deg: float, match_dec_deg: float
) -> tuple[float, float]:
    return tangent_plane_separation_arcsec(
        candidate.ra_deg, candidate.dec_deg, match_ra_deg, match_dec_deg
    )


def likelihood_ratio(
    separation_arcsec: tuple[float, float],
    combined_covariance: PositionCovariance,
    q_over_n: float,
) -> float:
    """LR = f(r) * (q/n). Scaffold simplification per requirement R4."""
    if q_over_n <= 0.0:
        raise ValueError(f"q_over_n must be positive, got {q_over_n}")
    pdf = positional_pdf(separation_arcsec[0], separation_arcsec[1], combined_covariance)
    return pdf * q_over_n


def many_way_posterior(
    priors: dict[Hypothesis, float],
    likelihoods: dict[Hypothesis, float],
) -> dict[Hypothesis, float]:
    """P(H_j|D) over {NO_COUNTERPART} u {match hypotheses}. Sums to 1.

    ``priors`` must include NO_COUNTERPART (hypothesis zero). Likelihoods are
    given for non-null hypotheses only; NO_COUNTERPART contributes no
    likelihood term (its LR is 1 by definition).
    """
    if Hypothesis.NO_COUNTERPART not in priors:
        raise ValueError("priors must include NO_COUNTERPART")
    pi0 = priors[Hypothesis.NO_COUNTERPART]
    denominator = pi0
    terms: dict[Hypothesis, float] = {}
    for hyp, lr in likelihoods.items():
        if hyp is Hypothesis.NO_COUNTERPART:
            continue
        if hyp not in priors:
            raise ValueError(f"missing prior for hypothesis {hyp}")
        terms[hyp] = priors[hyp] * lr
        denominator += terms[hyp]
    if denominator <= 0.0:
        raise ValueError("degenerate posterior denominator")
    posterior: dict[Hypothesis, float] = {Hypothesis.NO_COUNTERPART: pi0 / denominator}
    for hyp, num in terms.items():
        posterior[hyp] = num / denominator
    total = sum(posterior.values())
    if not math.isclose(total, 1.0, rel_tol=1e-9, abs_tol=1e-12):
        raise AssertionError(f"many-way posterior does not sum to 1: {total}")
    return posterior


def prior_sensitivity_table(
    pi_known_grid: list[float],
    lr_known: float,
    pi0: float,
) -> list[dict[str, float]]:
    """Sensitivity of the known-object posterior to the prior pi_K.

    Two-hypothesis reduction (known vs NO_COUNTERPART) for inspection:
    P(K|D) = pi_K * LR / (pi_0 + pi_K * LR). Returned as a table of
    {"pi_known", "lr_known", "posterior_known"} rows; used by tests to show
    the posterior shifts monotonically with the prior and never collapses to
    a universal 0.5 (parent section 3.7 calibration rule).
    """
    rows: list[dict[str, float]] = []
    for pi_known in pi_known_grid:
        posterior = (pi_known * lr_known) / (pi0 + pi_known * lr_known)
        rows.append({"pi_known": pi_known, "lr_known": lr_known, "posterior_known": posterior})
    return rows


def combine_catalog_matches(
    candidate: CandidatePosition,
    matches: list[CatalogMatch],
    propagated_positions: dict[str, tuple[float, float]],
    combined_covariances: dict[str, PositionCovariance],
    q_over_n: float,
) -> list[dict]:
    """Per-match LR bookkeeping shared by the engine and tests.

    Returns one dict per match:
    {catalog_object_id, hypothesis, separation_arcsec, likelihood_ratio,
     propagated (bool)} in match order.
    """
    out: list[dict] = []
    for match in matches:
        pos = propagated_positions.get(match.catalog_object_id)
        if pos is None:
            raise KeyError(f"no propagated position for match {match.catalog_object_id}")
        sep = match_separation_arcsec(candidate, pos[0], pos[1])
        cov = combined_covariances.get(match.catalog_object_id)
        if cov is None:
            raise KeyError(f"no combined covariance for match {match.catalog_object_id}")
        lr = likelihood_ratio(sep, cov, q_over_n)
        out.append(
            {
                "catalog_object_id": match.catalog_object_id,
                "hypothesis": match.hypothesis,
                "separation_arcsec": sep,
                "likelihood_ratio": lr,
                "propagated": pos[2] if len(pos) > 2 else True,
            }
        )
    return out