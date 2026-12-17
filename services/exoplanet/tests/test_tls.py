"""TLS corroboration tests (parent §3.8 item 3, R3).

Covers: independent search corroborating BLS (period match within tolerance
AND TLS SDE >= 7.1), the harmonic set (1:1, 1:2, 2:1), the disagreement path
(model comparison records both hypotheses - never selects the "more
desirable" answer), and the residual-after-masking informational scan.

BOUNDARY (D5/D11): the full transitleastsquares package is not a dependency;
these tests exercise the scaffold's TLS-compatible box-scan + shape diagnostic.
"""

from __future__ import annotations

import numpy as np
import pytest

from exoplanet.bls import bls_search
from exoplanet.models import BLSResult
from exoplanet.preprocessing import preprocess
from exoplanet.tls import harmonic_periods, model_comparison, tls_search


@pytest.fixture(scope="session")
def transit_pp(config, transit_lc):
    return preprocess(transit_lc, config.preprocessing,
                      max_trial_duration_days=config.bls.duration_max_days,
                      remove_outliers=False)


@pytest.fixture(scope="session")
def transit_bls(config, transit_pp):
    return bls_search(transit_pp, config.bls)


@pytest.fixture(scope="session")
def transit_tls(config, transit_pp, transit_bls):
    return tls_search(transit_pp, transit_bls, config.tls, config.bls)


def test_tls_corroborates_bls_on_injected_transit(config, transit_bls, transit_tls):
    t = transit_tls
    assert t.tls_sde is not None
    assert t.tls_sde >= config.tls.sde_min  # §3.8 item 3: SDE >= 7.1
    assert t.period_days is not None
    # period agreement within the 1% corroboration tolerance
    assert abs(t.period_days - transit_bls.period_days) / transit_bls.period_days <= 0.01
    assert t.corroborates is True
    assert t.disagreement is False


def test_harmonic_set_is_1to1_1to2_2to1(config):
    periods = harmonic_periods(3.0, config.tls.harmonics)
    assert periods == pytest.approx([3.0, 1.5, 6.0])
    assert config.tls.harmonics == [1.0, 0.5, 2.0]


def test_model_comparison_records_harmonics_without_autoselect(config, transit_bls):
    comp = model_comparison(transit_bls, transit_bls.period_days * 2.0, 9.0,
                            config.tls.harmonics)
    assert comp["selection_policy"] == "review_required_no_autoselect"
    assert comp["bls_period_days"] == pytest.approx(transit_bls.period_days, abs=1e-6)
    assert comp["tls_period_days"] == pytest.approx(transit_bls.period_days * 2.0, abs=1e-6)
    tested = comp["harmonics_tested"]
    assert len(tested) == 3
    # tls_period = 2P -> candidates [2P, P, 4P] -> ratios to BLS [1, 2, 4];
    # the 1:2 harmonic of 2P equals P (the classic alias case) and is the
    # only match - recorded, never auto-selected.
    ratios = sorted(entry["ratio_to_bls"] for entry in tested)
    assert ratios == pytest.approx([1.0, 2.0, 4.0])
    matches = [entry for entry in tested if entry["matches_bls"]]
    assert len(matches) == 1


def test_disagreement_when_periods_mismatch(config, transit_pp, transit_bls):
    """A BLS solution far from the data's real period must NOT corroborate:
    disagreement is recorded for review, never silently accepted."""
    fake = BLSResult(
        period_days=999.0, epoch_bjd_tdb=transit_bls.epoch_bjd_tdb,
        depth_ppm=transit_bls.depth_ppm, duration_hours=transit_bls.duration_hours,
        transit_count=transit_bls.transit_count, bls_depth_snr=transit_bls.bls_depth_snr,
        bls_sde=transit_bls.bls_sde, in_transit_mask=transit_bls.in_transit_mask,
        passed_gates=True,
    )
    t = tls_search(transit_pp, fake, config.tls, config.bls)
    assert t.corroborates is False
    assert t.disagreement is True
    assert t.model_comparison["selection_policy"] == "review_required_no_autoselect"


def test_residual_after_masking_is_informational(config, transit_bls, transit_tls):
    resid = transit_tls.model_comparison.get("residual_after_masking")
    assert resid is not None  # the accepted BLS signal was masked
    assert "informational" in resid["note"]
    assert "not a gated detection" in resid["note"]
    assert resid["secondary_period_days"] > 0.0


def test_trapezoid_shape_diagnostic_present(config, transit_bls, transit_tls):
    trap = transit_tls.model_comparison.get("trapezoid")
    assert trap is not None
    assert "ingress_fraction" in trap and "trapezoid_depth_ppm" in trap
    assert "box_depth_ppm" in trap
    if trap["ingress_fraction"] is not None:
        assert 0.0 <= trap["ingress_fraction"] <= 1.0
    assert trap["box_depth_ppm"] == pytest.approx(transit_bls.depth_ppm, abs=1e-3)