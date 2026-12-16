"""Phase 2 Option B - live catalog adapters (proof of concept).

Live-mode TAP adapters for Gaia DR4 + SIMBAD (PHASE2_LIVE_CATALOG_SCOPE.md).
The fixture-backed adapters (``crossmatch.adapters``) stay UNCHANGED - they
are the offline/test path. Live adapters implement the same
``CatalogAdapter`` protocol and return the same match shape, but query the
catalog service over HTTP under the parent 3.2 local safety budgets with
rate limiting, caching, and the 3.3 retry/circuit-breaker policy.

The engine is mode-transparent: ``crossmatch.adapters.build_adapters``
selects the fixture or live adapter per catalog from ``CatalogConfig.mode``.
"""

from __future__ import annotations

from typing import Any, Callable

from crossmatch.config import CatalogConfig, CrossmatchConfig
from crossmatch.live.cache import TTLCache, normalize_key
from crossmatch.live.http_client import (
    CircuitBreaker,
    CircuitOpenError,
    HttpClient,
    HttpError,
    HttpResponse,
)
from crossmatch.live.rate_limiter import TokenBucket
from crossmatch.live.tap_client import TapClient, TapError, TapResult, parse_votable

__all__ = [
    "CircuitBreaker",
    "CircuitOpenError",
    "HttpClient",
    "HttpError",
    "HttpResponse",
    "TapClient",
    "TapError",
    "TapResult",
    "TTLCache",
    "TokenBucket",
    "build_live_adapter",
    "normalize_key",
    "parse_votable",
]

_LIVE_ADAPTER_KEYS = ("gaia_dr4", "simbad")


def build_live_adapter(
    config: CrossmatchConfig,
    catalog_cfg: CatalogConfig,
    **injection: Any,
) -> Any:
    """Instantiate the live adapter for a catalog in live mode.

    ``injection`` (clock/wall_clock/sleep/http/tap) exists for tests;
    production callers pass nothing and get the real urllib transport.
    """
    if catalog_cfg.live is None:
        raise ValueError(
            f"catalog {catalog_cfg.key!r}: live mode requires live settings "
            "(config validation rejects this at load)"
        )
    if catalog_cfg.key == "gaia_dr4":
        from crossmatch.live.gaia_dr4_live import GaiaDR4LiveAdapter

        return GaiaDR4LiveAdapter(config, catalog_cfg, **injection)
    if catalog_cfg.key == "simbad":
        from crossmatch.live.simbad_live import SimbadLiveAdapter

        return SimbadLiveAdapter(config, catalog_cfg, **injection)
    raise ValueError(
        f"no live adapter implemented for catalog {catalog_cfg.key!r} "
        "(PoC covers gaia_dr4 + simbad; the other 4 catalogs follow the "
        "same pattern - see services/crossmatch/TODO.md)"
    )