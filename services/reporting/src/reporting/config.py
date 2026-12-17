"""Typed configuration loader for the reporting scaffold (R14).

Every path and policy value lives in the YAML config; nothing is hardcoded
in modules. Parent-fixed strings (§4.6 schema version, Appendix B.3
canonicalization rules) are spec, not policy, and are NOT configurable.

Invalid/missing/incomplete configuration raises :class:`ConfigError`; the
CLI maps it to exit code 2 (no silent defaults).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = "astra.reporting.config.v1"


class ConfigError(ValueError):
    """Raised for an invalid/missing/incomplete configuration (CLI exit 2)."""


def _require(section: dict[str, Any], name: str, key: str) -> Any:
    if key not in section:
        raise ConfigError(f"config: missing required key '{name}.{key}'")
    return section[key]


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name)
    if not isinstance(value, dict):
        raise ConfigError(f"config: missing or non-mapping section '{name}'")
    return value


@dataclass(frozen=True)
class PathsConfig:
    fixtures_dir: Path
    registry_stub: Path
    out_dir: Path


@dataclass(frozen=True)
class ReportDefaultsConfig:
    observatory: str | None
    instrument: str | None
    observer_program: str | None


@dataclass(frozen=True)
class ReportConfig:
    report_type: str
    discovery_or_rediscovery_pending: str
    discovery_or_rediscovery_rediscovery: str
    defaults: ReportDefaultsConfig


@dataclass(frozen=True)
class VoeventConfig:
    authority: str
    role: str


@dataclass(frozen=True)
class NamingConfig:
    default_year: int
    min_sequence_width: int


@dataclass(frozen=True)
class PdfConfig:
    page_width_pt: float
    page_height_pt: float
    font_size_pt: float
    margin_pt: float


@dataclass(frozen=True)
class ReportingConfig:
    schema_version: str
    base_dir: Path
    paths: PathsConfig
    report: ReportConfig
    voevent: VoeventConfig
    naming: NamingConfig
    pdf: PdfConfig

    @classmethod
    def load(cls, config_path: str | Path) -> "ReportingConfig":
        path = Path(config_path)
        if not path.is_file():
            raise ConfigError(f"config file not found: {config_path}")
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigError(f"config YAML parse error: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError("config root must be a mapping")

        schema_version = raw.get("schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ConfigError(
                f"unsupported schema_version {schema_version!r} (expected {SCHEMA_VERSION})"
            )

        base_dir = path.resolve().parent

        paths_raw = _section(raw, "paths")
        fixtures_dir = Path(_require(paths_raw, "paths", "fixtures_dir"))
        registry_stub = Path(_require(paths_raw, "paths", "registry_stub"))
        out_dir = Path(_require(paths_raw, "paths", "out_dir"))

        def resolve(p: Path) -> Path:
            return p if p.is_absolute() else (base_dir / p).resolve()

        paths = PathsConfig(
            fixtures_dir=resolve(fixtures_dir),
            registry_stub=resolve(registry_stub),
            out_dir=resolve(out_dir),
        )

        report_raw = _section(raw, "report")
        defaults_raw = _section(report_raw, "defaults") if isinstance(
            report_raw.get("defaults"), dict
        ) else None
        if defaults_raw is None:
            raise ConfigError("config: missing or non-mapping section 'report.defaults'")
        defaults = ReportDefaultsConfig(
            observatory=defaults_raw.get("observatory"),
            instrument=defaults_raw.get("instrument"),
            observer_program=defaults_raw.get("observer_program"),
        )
        report = ReportConfig(
            report_type=str(_require(report_raw, "report", "report_type")),
            discovery_or_rediscovery_pending=str(
                _require(report_raw, "report", "discovery_or_rediscovery_pending")
            ),
            discovery_or_rediscovery_rediscovery=str(
                _require(report_raw, "report", "discovery_or_rediscovery_rediscovery")
            ),
            defaults=defaults,
        )

        voevent_raw = _section(raw, "voevent")
        voevent = VoeventConfig(
            authority=str(_require(voevent_raw, "voevent", "authority")),
            role=str(_require(voevent_raw, "voevent", "role")),
        )

        naming_raw = _section(raw, "naming")
        naming = NamingConfig(
            default_year=int(_require(naming_raw, "naming", "default_year")),
            min_sequence_width=int(_require(naming_raw, "naming", "min_sequence_width")),
        )

        pdf_raw = _section(raw, "pdf")
        pdf = PdfConfig(
            page_width_pt=float(_require(pdf_raw, "pdf", "page_width_pt")),
            page_height_pt=float(_require(pdf_raw, "pdf", "page_height_pt")),
            font_size_pt=float(_require(pdf_raw, "pdf", "font_size_pt")),
            margin_pt=float(_require(pdf_raw, "pdf", "margin_pt")),
        )

        return cls(
            schema_version=str(schema_version),
            base_dir=base_dir,
            paths=paths,
            report=report,
            voevent=voevent,
            naming=naming,
            pdf=pdf,
        )