"""Avro schema loading and validation for the normalized alert contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from fastavro import parse_schema
from fastavro.validation import validate as avro_validate


class SchemaContractError(RuntimeError):
    """Raised when the schema file or expected fingerprint is invalid."""


class SchemaContract:
    """A parsed, immutable Avro contract with its SHA-256 fingerprint."""

    def __init__(self, schema: Mapping[str, Any], raw: str, sha256: str) -> None:
        self._schema = dict(schema)
        self._parsed = parse_schema(self._schema)
        self._raw = raw
        self._sha256 = sha256

    @classmethod
    def load(cls, path: Path | str, expected_sha256: str | None = None) -> "SchemaContract":
        schema_path = Path(path)
        if not schema_path.is_file():
            raise SchemaContractError(f"schema file not found: {schema_path}")
        raw = schema_path.read_text(encoding="utf-8")
        fingerprint = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if expected_sha256 is not None and fingerprint != expected_sha256:
            raise SchemaContractError(
                f"schema fingerprint mismatch: expected {expected_sha256}, got {fingerprint}"
            )
        try:
            schema = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SchemaContractError(f"schema is not valid JSON: {exc}") from exc
        if not isinstance(schema, dict) or schema.get("type") != "record":
            raise SchemaContractError("schema root must be an Avro record")
        return cls(schema, raw, fingerprint)

    @property
    def sha256(self) -> str:
        return self._sha256

    @property
    def name(self) -> str:
        return str(self._schema.get("name", ""))

    @property
    def namespace(self) -> str:
        return str(self._schema.get("namespace", ""))

    def validate(self, record: Mapping[str, Any]) -> None:
        """Validate a record; raises with a field path when invalid."""

        try:
            avro_validate(record, self._parsed, raise_errors=True, strict=True)
        except Exception as exc:
            raise SchemaContractError(f"record failed Avro validation: {exc}") from exc

    def is_valid(self, record: Mapping[str, Any]) -> bool:
        try:
            self.validate(record)
            return True
        except SchemaContractError:
            return False
