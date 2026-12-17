"""Typed configuration loader for the exoplanet track (R12: config-driven,
no hardcoded thresholds/paths). Mirrors the structural precedent of the
sibling services' config loaders: relative paths resolve against the config
file's directory; an invalid/missing config raises :class:`ConfigError` and
the CLI exits 2 (no silent defaults).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = "astra.exoplanet.config.v1"


class ConfigError(ValueError):
    """Raised for an invalid/missing/incomplete configuration (CLI exit 2)."""


def _require(section: dict[str, Any], key: str, section_name: str) -> Any:
    if key not in section:
        raise ConfigError(f"config: missing required key '{section_name}.{key}'")
    return section[key]


@dataclass(frozen=True)
class MissionDefaults:
    mission: str
    author: str
    cadence: str
    cadence_seconds: float


@dataclass(frozen=True)
class PreprocessingConfig:
    normalize_per_sector: bool
    flatten_window_min_factor: int
    outlier_sigma: float
    retain_raw_columns: list[str]


@dataclass(frozen=True)
class BLSConfig:
    period_min_days: float
    period_max_cap_days: float
    duration_min_days: float
    duration_max_days: float
    sde_min: float
    depth_snr_min: float
    min_transits: int
    min_transits_review: int
    frequency_oversample: int
    phase_offsets: int
    duration_grid_size: int
    refine_factor: int
    phase_bins: int
    quality_concentration_max: float


@dataclass(frozen=True)
class TLSConfig:
    sde_min: float
    harmonics: list[float]


@dataclass(frozen=True)
class VettingConfig:
    odd_even_pass: float
    odd_even_review: float
    secondary_eclipse_reject: float
    centroid_pass: float
    centroid_ambiguous: float
    contamination_radius_arcsec: float
    contamination_ratio_flag: float
    vshape_slope_threshold: float


@dataclass(frozen=True)
class ClassifierConfig:
    p_planet_candidate_threshold: float
    model_version: str
    labels: list[str]


@dataclass(frozen=True)
class RegistryConfig:
    tier_confirmed: float
    tier_probable: float
    tier_ambiguous: float
    period_tolerance_sigma: float
    period_tolerance_frac: float
    harmonics: list[float]
    sources: list[str]


@dataclass(frozen=True)
class PathsConfig:
    fixtures_dir: Path
    output_dir: Path


@dataclass(frozen=True)
class MastProductionConfig:
    cloud_provider: str
    cloud_region: str
    rate_limit: dict[str, Any]
    products: list[str]


@dataclass(frozen=True)
class ExoplanetConfig:
    schema_version: str
    config_path: Path
    mission_defaults: MissionDefaults
    preprocessing: PreprocessingConfig
    bls: BLSConfig
    tls: TLSConfig
    vetting: VettingConfig
    classifier: ClassifierConfig
    registry: RegistryConfig
    paths: PathsConfig
    mast_production: MastProductionConfig

    @property
    def base_dir(self) -> Path:
        return self.config_path.parent

    def resolve(self, relative: str | Path) -> Path:
        p = Path(relative)
        return p if p.is_absolute() else self.base_dir / p

    @classmethod
    def load(cls, path: str | Path) -> "ExoplanetConfig":
        config_path = Path(path).resolve()
        if not config_path.is_file():
            raise ConfigError(f"config file not found: {config_path}")
        try:
            raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"config YAML parse error: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError("config root must be a mapping")

        schema_version = raw.get("schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ConfigError(
                f"unsupported schema_version {schema_version!r} (expected {SCHEMA_VERSION!r})"
            )

        def sec(name: str) -> dict[str, Any]:
            s = raw.get(name)
            if not isinstance(s, dict):
                raise ConfigError(f"config: missing or non-mapping section '{name}'")
            return s

        md = sec("mission_defaults")
        mission_defaults = MissionDefaults(
            mission=str(_require(md, "mission", "mission_defaults")),
            author=str(_require(md, "author", "mission_defaults")),
            cadence=str(_require(md, "cadence", "mission_defaults")),
            cadence_seconds=float(_require(md, "cadence_seconds", "mission_defaults")),
        )

        pp = sec("preprocessing")
        preprocessing = PreprocessingConfig(
            normalize_per_sector=bool(_require(pp, "normalize_per_sector", "preprocessing")),
            flatten_window_min_factor=int(_require(pp, "flatten_window_min_factor", "preprocessing")),
            outlier_sigma=float(_require(pp, "outlier_sigma", "preprocessing")),
            retain_raw_columns=[str(c) for c in _require(pp, "retain_raw_columns", "preprocessing")],
        )

        b = sec("bls")
        bls = BLSConfig(
            period_min_days=float(_require(b, "period_min_days", "bls")),
            period_max_cap_days=float(_require(b, "period_max_cap_days", "bls")),
            duration_min_days=float(_require(b, "duration_min_days", "bls")),
            duration_max_days=float(_require(b, "duration_max_days", "bls")),
            sde_min=float(_require(b, "sde_min", "bls")),
            depth_snr_min=float(_require(b, "depth_snr_min", "bls")),
            min_transits=int(_require(b, "min_transits", "bls")),
            min_transits_review=int(_require(b, "min_transits_review", "bls")),
            frequency_oversample=int(_require(b, "frequency_oversample", "bls")),
            phase_offsets=int(_require(b, "phase_offsets", "bls")),
            duration_grid_size=int(_require(b, "duration_grid_size", "bls")),
            refine_factor=int(_require(b, "refine_factor", "bls")),
            phase_bins=int(_require(b, "phase_bins", "bls")),
            quality_concentration_max=float(_require(b, "quality_concentration_max", "bls")),
        )

        t = sec("tls")
        tls = TLSConfig(
            sde_min=float(_require(t, "sde_min", "tls")),
            harmonics=[float(h) for h in _require(t, "harmonics", "tls")],
        )

        v = sec("vetting")
        vetting = VettingConfig(
            odd_even_pass=float(_require(v, "odd_even_pass", "vetting")),
            odd_even_review=float(_require(v, "odd_even_review", "vetting")),
            secondary_eclipse_reject=float(_require(v, "secondary_eclipse_reject", "vetting")),
            centroid_pass=float(_require(v, "centroid_pass", "vetting")),
            centroid_ambiguous=float(_require(v, "centroid_ambiguous", "vetting")),
            contamination_radius_arcsec=float(_require(v, "contamination_radius_arcsec", "vetting")),
            contamination_ratio_flag=float(_require(v, "contamination_ratio_flag", "vetting")),
            vshape_slope_threshold=float(_require(v, "vshape_slope_threshold", "vetting")),
        )

        c = sec("classifier")
        classifier = ClassifierConfig(
            p_planet_candidate_threshold=float(
                _require(c, "p_planet_candidate_threshold", "classifier")
            ),
            model_version=str(_require(c, "model_version", "classifier")),
            labels=[str(x) for x in _require(c, "labels", "classifier")],
        )

        r = sec("registry")
        registry = RegistryConfig(
            tier_confirmed=float(_require(r, "tier_confirmed", "registry")),
            tier_probable=float(_require(r, "tier_probable", "registry")),
            tier_ambiguous=float(_require(r, "tier_ambiguous", "registry")),
            period_tolerance_sigma=float(_require(r, "period_tolerance_sigma", "registry")),
            period_tolerance_frac=float(_require(r, "period_tolerance_frac", "registry")),
            harmonics=[float(h) for h in _require(r, "harmonics", "registry")],
            sources=[str(s) for s in _require(r, "sources", "registry")],
        )

        p = sec("paths")
        paths = PathsConfig(
            fixtures_dir=cls._resolve(config_path, _require(p, "fixtures_dir", "paths")),
            output_dir=cls._resolve(config_path, _require(p, "output_dir", "paths")),
        )

        m = sec("mast_production")
        mast = MastProductionConfig(
            cloud_provider=str(_require(m, "cloud_provider", "mast_production")),
            cloud_region=str(_require(m, "cloud_region", "mast_production")),
            rate_limit=dict(_require(m, "rate_limit", "mast_production")),
            products=[str(x) for x in _require(m, "products", "mast_production")],
        )

        return cls(
            schema_version=schema_version,
            config_path=config_path,
            mission_defaults=mission_defaults,
            preprocessing=preprocessing,
            bls=bls,
            tls=tls,
            vetting=vetting,
            classifier=classifier,
            registry=registry,
            paths=paths,
            mast_production=mast,
        )

    @staticmethod
    def _resolve(config_path: Path, relative: str) -> Path:
        p = Path(relative)
        return p if p.is_absolute() else config_path.parent / p