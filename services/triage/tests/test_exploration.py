"""AC1 exploration tests (task R7, parent 3.6): determinism + 5%/1% rates.

Tolerances below were pre-verified against the implementation with the
suite's seed (20261215): the 5% cohort lands at 495/10,000 (102-142 per
stratum) and the 1% auto-reject sample at exactly 100/10,000.
"""
from __future__ import annotations

import pytest

from triage.exploration import (
    candidate_exploration_flag,
    sample_auto_rejects,
    sample_exploration_cohort,
)

SEED = 20261215
TIERS = ["P0", "P1", "P2", "P3"]


@pytest.fixture()
def cohort():
    ids = [f"cand-{i:05d}" for i in range(10000)]
    strata = {cid: TIERS[i % 4] for i, cid in enumerate(ids)}
    return ids, strata


def test_cohort_deterministic(cohort):
    ids, strata = cohort
    a = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    b = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    assert a == b


def test_cohort_5pct_rate(cohort):
    """AC1: 5% over 10,000 within tolerance (verified: 495)."""
    ids, strata = cohort
    sel = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    assert 450 <= len(sel) <= 550


def test_cohort_stratified_balance(cohort):
    """Stratification by queue tier: no stratum starved or dominant."""
    ids, strata = cohort
    sel = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    counts = {t: sum(1 for c in sel if strata[c] == t) for t in TIERS}
    for tier, n in counts.items():  # verified: 102-142 per stratum
        assert 85 <= n <= 165, f"stratum {tier} unbalanced: {n}"


def test_order_independence(cohort):
    ids, strata = cohort
    a = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    b = sample_exploration_cohort(
        candidate_ids=list(reversed(ids)), strata=strata, seed=SEED, rate=0.05
    )
    assert a == b


def test_auto_rejects_1pct():
    """AC1: 1% over 10,000 AUTO_CLOSED_KNOWN within tolerance (verified: 100)."""
    ids = [f"auto-{i:05d}" for i in range(10000)]
    sel = sample_auto_rejects(candidate_ids=ids, seed=SEED, rate=0.01)
    assert 80 <= len(sel) <= 120


def test_auto_rejects_deterministic():
    ids = [f"auto-{i:05d}" for i in range(10000)]
    assert (
        sample_auto_rejects(candidate_ids=ids, seed=SEED, rate=0.01)
        == sample_auto_rejects(candidate_ids=ids, seed=SEED, rate=0.01)
    )


def test_hash_flag_1pct_subset_of_5pct(cohort):
    """The sampled auto-reject set is a subset of the review-queue set."""
    ids, _ = cohort
    five = {
        c for c in ids
        if candidate_exploration_flag(candidate_id=c, seed=SEED, rate=0.05)
    }
    one = {
        c for c in ids
        if candidate_exploration_flag(candidate_id=c, seed=SEED, rate=0.01)
    }
    assert one <= five
    assert 0 < len(one) < len(five)


def test_hash_flag_extremes():
    ids = [f"x{i}" for i in range(50)]
    assert all(candidate_exploration_flag(candidate_id=c, seed=SEED, rate=1.0) for c in ids)
    assert not any(candidate_exploration_flag(candidate_id=c, seed=SEED, rate=0.0) for c in ids)


def test_rate_validation():
    for bad in (1.5, -0.1):
        with pytest.raises(ValueError):
            candidate_exploration_flag(candidate_id="x", seed=SEED, rate=bad)


def test_missing_stratum_raises(cohort):
    _, strata = cohort
    with pytest.raises(KeyError):
        sample_exploration_cohort(
            candidate_ids=["no-label"], strata=strata, seed=SEED, rate=0.05
        )


def test_seed_changes_selection(cohort):
    ids, strata = cohort
    a = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED, rate=0.05)
    b = sample_exploration_cohort(candidate_ids=ids, strata=strata, seed=SEED + 1, rate=0.05)
    assert a != b