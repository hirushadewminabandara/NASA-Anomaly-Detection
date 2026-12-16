"""In-memory TTL cache tests (injected clock - deterministic expiry).

Parent section 3.2: "cache by release+ADQL+region" - the canonical key
normalizes query whitespace, region key order, and float precision.
"""

from __future__ import annotations

import pytest

from crossmatch.live.cache import TTLCache, normalize_key


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_hit_and_miss() -> None:
    cache = TTLCache(100.0)
    cache.set("k", "v")
    assert cache.get("k") == "v"
    assert cache.get("missing") is None
    assert len(cache) == 1


def test_ttl_expiry_evicts() -> None:
    clock = FakeClock()
    cache = TTLCache(10.0, clock=clock)
    cache.set("k", "v")
    assert cache.get("k") == "v"
    clock.now = 11.0
    assert cache.get("k") is None
    assert len(cache) == 0


def test_key_normalization_query_and_region() -> None:
    k1 = normalize_key("gaia_dr4", "DR4", "SELECT  a   FROM t", {"ra_deg": 150.0, "dec_deg": 2.0})
    k2 = normalize_key("gaia_dr4", "DR4", "SELECT a FROM t", {"dec_deg": 2.0, "ra_deg": 150.0})
    assert k1 == k2  # query whitespace + region key order normalized

    k3 = normalize_key("gaia_dr4", "DR3", "SELECT a FROM t", {"ra_deg": 150.0, "dec_deg": 2.0})
    assert k3 != k1  # release is part of the key (3.2: release+ADQL+region)

    k4 = normalize_key("gaia_dr4", "DR4", "SELECT a FROM t", {"ra_deg": 150.0000001, "dec_deg": 2.0})
    assert k4 == k2  # floats round to 1e-6 (sub-masdeg jitter hits the same entry)


def test_max_entries_evicts_oldest() -> None:
    cache = TTLCache(100.0, max_entries=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)  # overflow -> "a" evicted
    assert cache.get("a") is None
    assert cache.get("b") == 2
    assert cache.get("c") == 3


def test_invalidate_and_clear() -> None:
    cache = TTLCache(100.0)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.invalidate("a")
    assert cache.get("a") is None
    cache.clear()
    assert len(cache) == 0


def test_invalid_ttl_raises() -> None:
    with pytest.raises(ValueError):
        TTLCache(0.0)
