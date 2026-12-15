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
    # MPC-specific (ignored by other catalogs)
    aperture_min_arcsec: float = 5.0
    aperture_max_arcsec: float = 300.0
    ephemeris_sky_sigma_arcsec: float = 1.0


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