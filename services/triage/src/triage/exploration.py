"""Stratified random exploration and sampled auto-reject (task R7, parent
section 3.6).

Parent section 3.6 reserves:

- 5% of review capacity for stratified random candidates (exploration),
- 1% of AUTO_CLOSED_KNOWN candidates for sampled audit (auto-reject
  verification sample).

Both rates and the seed come from config (exploration.review_rate,
exploration.auto_reject_rate, exploration.seed). All selection is
deterministic given (seed, cohort membership): the same seed produces the
same flags across runs, which the audit trail requires.

Stratification: section 3.6 does not fix the strata variable; the cohort
sampler stratifies by queue tier (a recorded workaround, TODO.md). Within
each stratum members are processed in sorted-id order with a per-stratum RNG
seeded from the config seed, so results are independent of input ordering.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Iterable, Mapping


def _seeded_rng(seed: int, label: str) -> random.Random:
    """Deterministic RNG for one (seed, label) pair."""
    digest = hashlib.sha256(f"{seed}|{label}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def candidate_exploration_flag(*, candidate_id: str, seed: int, rate: float) -> bool:
    """Per-candidate deterministic exploration flag for single-candidate
    decisions (the CLI path). Uses a hash-based uniform draw so the flag is
    stable for a given (candidate_id, seed, rate) triple.

    For a cohort, prefer :func:`sample_exploration_cohort` which applies the
    stratified sampler.
    """
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"rate must be within [0, 1], got {rate!r}")
    digest = hashlib.sha256(f"{seed}|{candidate_id}".encode("utf-8")).digest()
    u = int.from_bytes(digest, "big") / float(1 << 256)
    return u < rate


def sample_exploration_cohort(
    *,
    candidate_ids: Iterable[str],
    strata: Mapping[str, str],
    seed: int,
    rate: float,
) -> set[str]:
    """Stratified random exploration sample over a cohort.

    ``strata`` maps candidate_id -> stratum label (e.g. queue tier). Each
    stratum is sampled independently with its own deterministic RNG; members
    within a stratum are processed in sorted-id order. Returns the set of
    selected candidate ids. Deterministic: same seed + same cohort membership
    (as a set) -> same selection, regardless of input ordering.
    """
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"rate must be within [0, 1], got {rate!r}")

    by_stratum: dict[str, list[str]] = {}
    for cid in candidate_ids:
        label = strata.get(cid)
        if label is None:
            raise KeyError(f"no stratum label for candidate {cid!r}")
        by_stratum.setdefault(label, []).append(cid)

    selected: set[str] = set()
    for label in sorted(by_stratum):
        members = sorted(by_stratum[label])
        rng = _seeded_rng(seed, f"exploration:{label}")
        for cid in members:
            if rng.random() < rate:
                selected.add(cid)
    return selected


def sample_auto_rejects(
    *,
    candidate_ids: Iterable[str],
    seed: int,
    rate: float,
) -> set[str]:
    """1% sampled audit over AUTO_CLOSED_KNOWN candidates (parent section
    3.6). Flat (unstratified) seeded sampler."""
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"rate must be within [0, 1], got {rate!r}")
    members = sorted(candidate_ids)
    rng = _seeded_rng(seed, "auto_reject")
    return {cid for cid in members if rng.random() < rate}