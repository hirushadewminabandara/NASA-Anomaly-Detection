"""Likelihood-core tests: tangent-plane geometry, Gaussian PDF, LR, many-way
posterior, prior sensitivity (parent 3.7 math, Phase 1 R4)."""

from __future__ import annotations

import math

import pytest

from crossmatch.adapter_protocol import CandidatePosition, Hypothesis, PositionCovariance
from crossmatch.likelihood import (
    likelihood_ratio,
    many_way_posterior,
    match_separation_arcsec,
    positional_pdf,
    prior_sensitivity_table,
    sigmoid,
    tangent_plane_separation_arcsec,
)


def test_sigmoid_basics():
    assert sigmoid(0.0) == pytest.approx(0.5)
    assert sigmoid(20.0) == pytest.approx(1.0, abs=1e-8)
    assert sigmoid(-20.0) == pytest.approx(0.0, abs=1e-8)
    assert sigmoid(2.0) > sigmoid(1.0) > sigmoid(0.0)


def test_tangent_plane_zero_separation():
    xi, eta = tangent_plane_separation_arcsec(150.0, 2.0, 150.0, 2.0)
    assert xi == pytest.approx(0.0, abs=1e-12)
    assert eta == pytest.approx(0.0, abs=1e-12)


def test_tangent_plane_one_arcsec_east_and_north():
    xi, eta = tangent_plane_separation_arcsec(0.0, 0.0, 1.0 / 3600.0, 0.0)
    assert xi == pytest.approx(1.0, abs=1e-9)
    assert eta == pytest.approx(0.0, abs=1e-12)
    xi, eta = tangent_plane_separation_arcsec(0.0, 0.0, 0.0, 1.0 / 3600.0)
    assert xi == pytest.approx(0.0, abs=1e-12)
    assert eta == pytest.approx(1.0, abs=1e-9)


def test_tangent_plane_ra_shrinks_by_cos_dec():
    # 1 arcsec of RA at dec=60 deg is 0.5 arcsec on the sky.
    xi, eta = tangent_plane_separation_arcsec(0.0, 60.0, 1.0 / 3600.0, 60.0)
    assert xi == pytest.approx(0.5, rel=1e-6)
    assert eta == pytest.approx(0.0, abs=1e-12)


def test_positional_pdf_peak_and_decay():
    cov = PositionCovariance(var_ra_arcsec2=0.0025, cov_ra_dec_arcsec2=0.0, var_dec_arcsec2=0.0025)
    peak = positional_pdf(0.0, 0.0, cov)
    assert peak == pytest.approx(1.0 / (2.0 * math.pi * 0.0025), rel=1e-9)
    assert positional_pdf(0.1, 0.0, cov) < peak
    assert positional_pdf(0.0, 0.1, cov) < peak
    assert positional_pdf(0.3, 0.3, cov) < positional_pdf(0.1, 0.1, cov)


def test_positional_pdf_rejects_non_positive_determinant():
    bad = PositionCovariance(var_ra_arcsec2=0.0025, cov_ra_dec_arcsec2=0.05, var_dec_arcsec2=0.0025)
    with pytest.raises(ValueError):
        positional_pdf(0.0, 0.0, bad)


def test_likelihood_ratio_is_pdf_times_q_over_n():
    cov = PositionCovariance(var_ra_arcsec2=0.0025, cov_ra_dec_arcsec2=0.0, var_dec_arcsec2=0.0021)
    sep = (0.05, 0.03)
    pdf = positional_pdf(*sep, cov)
    assert likelihood_ratio(sep, cov, 200.0) == pytest.approx(pdf * 200.0, rel=1e-12)


def test_likelihood_ratio_rejects_nonpositive_q_over_n():
    cov = PositionCovariance(var_ra_arcsec2=0.0025, cov_ra_dec_arcsec2=0.0, var_dec_arcsec2=0.0021)
    with pytest.raises(ValueError):
        likelihood_ratio((0.0, 0.0), cov, 0.0)


def test_many_way_posterior_single_known_hypothesis():
    # Scaffold semantics (documented in likelihood.py): hypotheses with no
    # likelihood term contribute no mass to the denominator - their prior is
    # not folded in as LR=1. Only NO_COUNTERPART and the observed hypotheses
    # share the normalization. (Deferred to calibration: full-hypothesis-set
    # normalization; see TODO.md.)
    priors = {
        Hypothesis.NO_COUNTERPART: 0.90,
        Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 0.02,
        Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT: 0.005,
    }
    post = many_way_posterior(priors, {Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 9000.0})
    denom = 0.90 + 0.02 * 9000.0
    assert post[Hypothesis.SAME_ASTROPHYSICAL_OBJECT] == pytest.approx(0.02 * 9000.0 / denom, rel=1e-12)
    assert post[Hypothesis.NO_COUNTERPART] == pytest.approx(0.90 / denom, rel=1e-12)
    assert sum(post.values()) == pytest.approx(1.0, abs=1e-12)
    # The unobserved SSO hypothesis is simply absent from the posterior.
    assert Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT not in post


def test_many_way_posterior_requires_no_counterpart_prior():
    with pytest.raises(ValueError):
        many_way_posterior({Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 1.0}, {})


def test_many_way_posterior_requires_prior_for_every_likelihood_hypothesis():
    priors = {Hypothesis.NO_COUNTERPART: 0.9, Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 0.1}
    with pytest.raises(ValueError):
        many_way_posterior(priors, {Hypothesis.HOST_OR_RELATED_OBJECT: 5.0})


def test_many_way_posterior_multiple_hypotheses():
    priors = {
        Hypothesis.NO_COUNTERPART: 0.90,
        Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 0.02,
        Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT: 0.005,
    }
    post = many_way_posterior(
        priors,
        {
            Hypothesis.SAME_ASTROPHYSICAL_OBJECT: 100.0,
            Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT: 10.0,
        },
    )
    denom = 0.90 + 0.02 * 100.0 + 0.005 * 10.0
    assert post[Hypothesis.SAME_ASTROPHYSICAL_OBJECT] == pytest.approx(2.0 / denom, rel=1e-9)
    assert post[Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT] == pytest.approx(0.05 / denom, rel=1e-9)
    assert sum(post.values()) == pytest.approx(1.0, abs=1e-12)


def test_prior_sensitivity_table_monotonic_and_not_universal_half():
    rows = prior_sensitivity_table([0.001, 0.01, 0.03, 0.10, 0.50], lr_known=100.0, pi0=0.90)
    assert len(rows) == 5
    posteriors = [row["posterior_known"] for row in rows]
    assert posteriors == sorted(posteriors)  # monotonic increasing in pi_K
    assert len(set(posteriors)) == 5  # never collapses to a universal value
    # Two-hypothesis reduction check: P = pi_K*LR / (pi_0 + pi_K*LR) with
    # pi_0 = 1 - pi_K is NOT the formula used here; the service keeps pi_0
    # fixed at the NO_COUNTERPART prior, so recompute with pi0=0.90.
    for row in rows:
        expected = row["pi_known"] * 100.0 / (0.90 + row["pi_known"] * 100.0)
        assert row["posterior_known"] == pytest.approx(expected, rel=1e-12)


def test_match_separation_arcsec_uses_candidate_position():
    cand = CandidatePosition(
        ra_deg=150.0,
        dec_deg=2.0,
        covariance=PositionCovariance(0.0025, 0.0, 0.0021),
        epoch_mjd_tdb=60000.0,
    )
    xi, eta = match_separation_arcsec(cand, 150.0, 2.0)
    assert (xi, eta) == (pytest.approx(0.0, abs=1e-12), pytest.approx(0.0, abs=1e-12))