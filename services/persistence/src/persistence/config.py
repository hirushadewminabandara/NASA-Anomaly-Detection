"""Typed configuration loader for the persistence scaffold.

Mirrors the structural precedent of services/crossmatch/config.py
(config-driven, no hardcoded paths; relative paths resolve against the
config file's directory). PHASE2_PERSISTENCE_SCOPE.md D1/R12.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = "astra.persistence.config.v1"

#: The SQLite in-memory sentinel - never resolved against the config dir.
MEMORY = ":memory:"


@dataclass(frozen=True)
class PersistenceConfig:
    schema_version: str
    config_path: Path
    db_path: Path
    migrations_dir: Path
    pragmas: dict[str, Any] = field(default_factory=dict)

    @property
    def base_dir(self) -> Path:
        return self.config_path.parent

    @property
    def is_memory(self) -> bool:
        return str(self.db_path) == MEMORY

    @classmethod
    def load(cls, path: str | Path) -> "PersistenceConfig":
        config_path = Path(path).resolve()
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        schema_version = raw.get("schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"unsupported schema_version {schema_version!r} (expected {SCHEMA_VERSION!r})"
            )
        db_raw = str((raw.get("database") or {}).get("path", "persistence.sqlite3"))
        db_path = Path(db_raw) if db_raw == MEMORY else cls._resolve(config_path, db_raw)
        mig_raw = str((raw.get("migrations") or {}).get("dir", "migrations"))
        migrations_dir = cls._resolve(config_path, mig_raw)
        pragmas: dict[str, Any] = dict(raw.get("pragmas") or {})
        # foreign_keys MUST be on for the section 4.7 FK constraints to bind.
        pragmas["foreign_keys"] = True
        return cls(
            schema_version=schema_version,
            config_path=config_path,
            db_path=db_path,
            migrations_dir=migrations_dir,
            pragmas=pragmas,
        )

    @staticmethod
    def _resolve(config_path: Path, relative: str) -> Path:
        p = Path(relative)
        return p if p.is_absolute() else config_path.parent / p