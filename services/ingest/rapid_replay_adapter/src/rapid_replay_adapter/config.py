"""Typed configuration for the Phase 1 RAPID replay adapter."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field


class AdapterConfig(BaseModel):
    """Runtime configuration loaded from YAML.

    Paths may be relative to the YAML file and are resolved once at load time.
    No URL or provider credential is used in replay mode.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1)
    mode: Literal["replay"] = "replay"
    native_schema_id: str = Field(min_length=1)
    adapter_version: str = Field(min_length=1)
    normalization_version: str = Field(min_length=1)
    schema_path: Path
    replay_dir: Path
    expected_schema_sha256: str | None = None
    quarantine_dir: Path
    output_dir: Path
    checkpoint_path: Path
    code_commit: str = Field(min_length=1)
    container_digest: str = Field(min_length=1)
    config_hash: str = Field(min_length=64, pattern=r"^[0-9a-f]{64}$")
    required_product_kinds: frozenset[str] = Field(
        default_factory=lambda: frozenset({"SCIENCE", "REFERENCE", "DIFFERENCE"})
    )
    # Phase 2 FITS bridge (Option A): deterministic science+reference cutouts
    # per normalized alert. cutout_dir defaults to <output_dir>/cutouts.
    cutout_dir: Path | None = None
    cutout_shape_pix: int = Field(default=128, ge=32, le=128)
    emit_cutouts: bool = True

    @classmethod
    def from_yaml(cls, path: Path | str) -> Self:
        config_path = Path(path)
        if not config_path.is_file():
            raise FileNotFoundError(f"configuration file not found: {config_path}")
        raw_bytes = config_path.read_bytes()
        raw = yaml.safe_load(raw_bytes.decode("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("configuration YAML must contain a mapping")
        raw["config_hash"] = hashlib.sha256(raw_bytes).hexdigest()
        instance = cls.model_validate(raw)
        base_dir = config_path.resolve().parent
        update: dict = {
            "schema_path": _resolve(base_dir, instance.schema_path),
            "replay_dir": _resolve(base_dir, instance.replay_dir),
            "quarantine_dir": _resolve(base_dir, instance.quarantine_dir),
            "output_dir": _resolve(base_dir, instance.output_dir),
            "checkpoint_path": _resolve(base_dir, instance.checkpoint_path),
        }
        if instance.cutout_dir is not None:
            update["cutout_dir"] = _resolve(base_dir, instance.cutout_dir)
        resolved = instance.model_copy(update=update)
        return resolved

    @property
    def config_hash(self) -> str:
        """Hash of the exact YAML bytes, supplied by the loader."""

        raise NotImplementedError("config_hash is populated by from_yaml")

    @property
    def output_records_path(self) -> Path:
        return self.output_dir / "normalized.alert.v1.jsonl"

    @property
    def quarantine_records_path(self) -> Path:
        return self.quarantine_dir / "quarantine.jsonl"

    @property
    def resolved_cutout_dir(self) -> Path:
        """Cutout output directory (defaults under output_dir/cutouts)."""
        return self.cutout_dir if self.cutout_dir is not None else self.output_dir / "cutouts"


def _resolve(base_dir: Path, value: Path) -> Path:
    return value if value.is_absolute() else (base_dir / value).resolve()
