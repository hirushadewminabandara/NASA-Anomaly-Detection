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
from crossmatch.live.base import LiveQueryAdapterBase, SchemaDriftError
from crossmatch.live.cache import TTLCache, normalize_key
from crossmatch.live.http_client import (
    CircuitBreaker,
    CircuitOpenError,
    HttpClient,
    HttpError,
    HttpResponse,
)
from crossmatch.live.rate_limiter import ConcurrencyGuard, TokenBucket
from crossmatch.live.tap_client import TapClient, TapError, TapResult, parse_votable

__all__ = [
    "CircuitBreaker",
    "CircuitOpenError",
    "ConcurrencyGuard",
    "HttpClient",
    "HttpError",
    "HttpResponse",
    "LiveQueryAdapterBase",
    "SchemaDriftError",
    "TapClient",
    "TapError",
    "TapResult",
    "TTLCache",
    "TokenBucket",
    "build_live_adapter",
    "normalize_key",
    "parse_votable",
]

_LIVE_ADAPTER_KEYS = ("gaia_dr4", "simbad", "twomass", "allwise", "ned", "mpc")


def build_live_adapter(
    config: CrossmatchConfig,
    catalog_cfg: CatalogConfig,
    **injection: Any,
) -> Any:
    """Instantiate the live adapter for a catalog in live mode.

    ``injection`` (clock/wall_clock/sleep/http/tap) exists for tests;
    production callers pass nothing and get the real urllib transport.
    All 6 required catalogs are implemented (Phase 2 Option B completion:
    gaia_dr4 + simbad PoC, then twomass/allwise/ned/mpc on the shared
    ``LiveQueryAdapterBase``).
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
    if catalog_cfg.key == "twomass":
        from crossmatch.live.twomass_live import TwoMassLiveAdapter

        return TwoMassLiveAdapter(config, catalog_cfg, **injection)
    if catalog_cfg.key == "allwise":
        from crossmatch.live.allwise_live import AllwiseLiveAdapter

        return AllwiseLiveAdapter(config, catalog_cfg, **injection)
    if catalog_cfg.key == "ned":
        from crossmatch.live.ned_live import NedLiveAdapter

        return NedLiveAdapter(config, catalog_cfg, **injection)
    if catalog_cfg.key == "mpc":
        from crossmatch.live.mpc_live import MpcLiveAdapter

        return MpcLiveAdapter(config, catalog_cfg, **injection)
    raise ValueError(
        f"no live adapter implemented for catalog {catalog_cfg.key!r} "
        f"(known live catalogs: {_LIVE_ADAPTER_KEYS})"
    )