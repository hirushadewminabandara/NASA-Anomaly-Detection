"""In-memory TTL cache for live catalog queries (parent section 3.2:
"cache by release+ADQL+region").

Disk persistence is deferred (TODO.md). Keys are canonical: catalog +
release + normalized query string + rounded region, so equivalent queries
(parameter order, sub-masdeg float jitter) hit the same entry. The injected
clock keeps TTL behavior fully deterministic in tests.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

#: Floats round to 1e-6 (sub-masdeg at typical survey resolutions).
_KEY_FLOAT_PRECISION = 6


def _round_region(obj: Any) -> Any:
    if isinstance(obj, float):
        return round(obj, _KEY_FLOAT_PRECISION)
    if isinstance(obj, dict):
        return {str(k): _round_region(obj[k]) for k in sorted(obj, key=str)}
    if isinstance(obj, (list, tuple)):
        return [_round_region(v) for v in obj]
    return obj


def normalize_key(catalog: str, release: str, query: str, region: dict[str, Any]) -> str:
    """Canonical cache key: whitespace-normalized query, sorted/rounded
    region, JSON-serialized with sorted keys (stable across runs)."""
    payload = {
        "catalog": catalog,
        "release": release,
        "query": " ".join(query.split()),
        "region": _round_region(region),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


class TTLCache:
    """Bounded in-memory TTL cache. Oldest entries evict on overflow."""

    def __init__(
        self,
        ttl_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 256,
    ) -> None:
        if ttl_s <= 0.0:
            raise ValueError(f"ttl_s must be positive, got {ttl_s}")
        self._ttl = ttl_s
        self._clock = clock
        self._max_entries = max_entries
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if self._clock() - stored_at > self._ttl:
            del self._store[key]
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (self._clock(), value)
        while len(self._store) > self._max_entries:
            # dict preserves insertion order: evict the oldest.
            oldest = next(iter(self._store))
            del self._store[oldest]

    def invalidate(self, key: str) -> None:
        self._store.pop(key, None)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)
