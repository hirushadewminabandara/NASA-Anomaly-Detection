"""Typed configuration loader for the cross-match service.

Mirrors the structural precedent of services/ingest/rapid_replay_adapter/
(config-driven, no hardcoded paths). All relative paths in the YAML resolve
against the directory containing the config file. Tier boundaries are fixed
by parent section 3.7 / Phase 1 Appendix B.5 and are deliberately not part
of this config surface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from crossmatch.dependency_groups import DependencyGroup, build_groups
from crossmatch.epoch import EpochConfig

SCHEMA_VERSION = "astra.crossmatch.config.v1"


@dataclass(frozen=True)
class LiveSettings:
    """Per-catalog live-mode settings (Phase 2 Option B, PoC).

    ``endpoint`` is the TAP base URL (parent section 3.2); the remaining
    fields are the local safety budget + client behavior. Defaults follow
    parent sections 3.2/3.3. Endpoints are configuration, never hardcoded
    in adapters. See PHASE2_LIVE_CATALOG_SCOPE.md.
    """

    endpoint: str
    table: str | None = None  # Gaia: gaiadr4.gaia_source; SIMBAD: simbad.basic
    release: str | None = None  # release label for the cache key + result
    rate_limit_per_s: float = 1.0  # parent 3.2 local safety budget
    concurrency: int = 1  # in-flight query limit (parent 3.2: NED/MPC
    # "one automated query at a time"; >1 for NED would violate 3.2)
    timeout_s: float = 30.0
    max_attempts: int = 8  # parent 3.3
    cache_ttl_s: float = 3600.0  # D3: per-candidate queries
    snapshot_max_age_h: float = 6.0  # parent 3.2 SIMBAD row; used when a
    # response carries a snapshot date (D6 STALE_SNAPSHOT)


@dataclass(frozen=True)
class CatalogConfig:
    key: str
    display_name: str
    required: bool = True
    point_source_radius_arcsec: float = 1.5
    extended_radius_arcsec_max: float = 5.0
    q_over_n: float = 1.0
    coverage_weight: float = 1.0
    dependency_group: str | None = None
    aggregator: bool = False
    # MPC-only fields
    aperture_min_arcsec: float = 5.0
    aperture_max_arcsec: float = 300.0
    ephemeris_sky_sigma_arcsec: float = 1.0
    # Phase 2 Option B (PoC): per-catalog mode + live settings. Default
    # "fixture" keeps the offline path unchanged (the 60 existing tests).
    mode: str = "fixture"
    live: LiveSettings | None = None


@dataclass(frozen=True)
class CrossmatchConfig:
    schema_version: str
    config_path: Path
    fixture_dir: Path
    required_catalogs: tuple[str, ...]
    catalogs: dict[str, CatalogConfig]
    hypothesis_priors: dict[str, float]
    known_hypotheses: tuple[str, ...]
    dependency_groups: dict[str, DependencyGroup]
    systematic_floor_arcsec: float
    epoch: EpochConfig
    coverage_utility_floor: float

    @property
    def base_dir(self) -> Path:
        return self.config_path.parent

    def resolve(self, relative: str | Path) -> Path:
        p = Path(relative)
        return p if p.is_absolute() else (self.base_dir / p)

    @classmethod
    def load(cls, path: str | Path) -> "CrossmatchConfig":
        config_path = Path(path).resolve()
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("config root must be a mapping")
        version = raw.get("schema_version")
        if version != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version {version!r}, expected {SCHEMA_VERSION!r}")

        base = config_path.parent
        fixture_rel = raw.get("fixture_dir")
        if not fixture_rel:
            raise ValueError("fixture_dir is required")
        fixture_dir = Path(fixture_rel)
        if not fixture_dir.is_absolute():
            fixture_dir = base / fixture_dir
        fixture_dir = fixture_dir.resolve()
        if not fixture_dir.is_dir():
            raise FileNotFoundError(f"fixture_dir does not exist: {fixture_dir}")

        required_catalogs = tuple(raw.get("required_catalogs") or ())
        if not required_catalogs:
            raise ValueError("required_catalogs is required")

        catalogs_raw = raw.get("catalogs") or {}
        catalogs: dict[str, CatalogConfig] = {}
        for key in required_catalogs:
            spec = catalogs_raw.get(key)
            if spec is None:
                raise ValueError(f"required catalog {key!r} has no configuration entry")
            mode = str(spec.get("mode", "fixture"))
            if mode not in ("fixture", "live"):
                raise ValueError(
                    f"catalog {key!r}: mode must be 'fixture' or 'live', got {mode!r}"
                )
            live = None
            live_raw = spec.get("live")
            if live_raw is not None:
                if not isinstance(live_raw, dict):
                    raise ValueError(f"catalog {key!r}: live settings must be a mapping")
                endpoint = live_raw.get("endpoint")
                if not endpoint:
                    raise ValueError(
                        f"catalog {key!r}: live.endpoint is required when live settings are present"
                    )
                concurrency = int(live_raw.get("concurrency", 1))
                if concurrency < 1:
                    raise ValueError(
                        f"catalog {key!r}: live.concurrency must be >= 1, got {concurrency}"
                    )
                live = LiveSettings(
                    endpoint=str(endpoint),
                    table=live_raw.get("table"),
                    release=live_raw.get("release"),
                    rate_limit_per_s=float(live_raw.get("rate_limit_per_s", 1.0)),
                    concurrency=concurrency,
                    timeout_s=float(live_raw.get("timeout_s", 30.0)),
                    max_attempts=int(live_raw.get("max_attempts", 8)),
                    cache_ttl_s=float(live_raw.get("cache_ttl_s", 3600.0)),
                    snapshot_max_age_h=float(live_raw.get("snapshot_max_age_h", 6.0)),
                )
            if mode == "live" and live is None:
                raise ValueError(f"catalog {key!r}: mode 'live' requires a live settings block")
            catalogs[key] = CatalogConfig(
                key=key,
                display_name=str(spec.get("display_name", key)),
                required=bool(spec.get("required", True)),
                point_source_radius_arcsec=float(spec.get("point_source_radius_arcsec", 1.5)),
                extended_radius_arcsec_max=float(spec.get("extended_radius_arcsec_max", 5.0)),
                q_over_n=float(spec.get("q_over_n", 1.0)),
                coverage_weight=float(spec.get("coverage_weight", 1.0)),
                dependency_group=spec.get("dependency_group"),
                aggregator=bool(spec.get("aggregator", False)),
                aperture_min_arcsec=float(spec.get("aperture_min_arcsec", 5.0)),
                aperture_max_arcsec=float(spec.get("aperture_max_arcsec", 300.0)),
                ephemeris_sky_sigma_arcsec=float(spec.get("ephemeris_sky_sigma_arcsec", 1.0)),
                mode=mode,
                live=live,
            )

        priors_raw = raw.get("hypothesis_priors") or {}
        if not priors_raw:
            raise ValueError("hypothesis_priors is required")
        hypothesis_priors = {str(k): float(v) for k, v in priors_raw.items()}
        total = sum(hypothesis_priors.values())
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"hypothesis_priors must sum to 1.0 within 1e-9, got {total}")

        known = tuple(raw.get("known_hypotheses") or ())
        if not known:
            raise ValueError("known_hypotheses is required")
        for hyp in known:
            if hyp not in hypothesis_priors:
                raise ValueError(f"known hypothesis {hyp!r} missing from hypothesis_priors")

        groups = build_groups(raw.get("dependency_groups") or {})

        epoch = EpochConfig.from_dict(raw.get("epoch_propagation") or {})

        return cls(
            schema_version=str(version),
            config_path=config_path,
            fixture_dir=fixture_dir,
            required_catalogs=required_catalogs,
            catalogs=catalogs,
            hypothesis_priors=hypothesis_priors,
            known_hypotheses=known,
            dependency_groups=groups,
            systematic_floor_arcsec=float(raw.get("systematic_floor_arcsec", 0.001)),
            epoch=epoch,
            coverage_utility_floor=float(raw.get("coverage_utility_floor", 0.80)),
        )