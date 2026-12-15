"""Sanitized poison-packet quarantine output."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_MAX_DETAIL_LENGTH = 500


def sanitize_reason(reason: str) -> str:
    """Return a short, printable reason without raw payload content."""

    cleaned = _CONTROL_CHARACTERS.sub(" ", reason)
    cleaned = " ".join(cleaned.split())
    return cleaned[:_MAX_DETAIL_LENGTH]


class QuarantineWriter:
    """Append sanitized JSONL quarantine records to a configured path."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def append(
        self,
        *,
        reason_code: str,
        source_path: str,
        record_offset: int,
        detail: str,
        payload_sha256: str | None = None,
        native_schema_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "schema_version": "astra.quarantine.replay.v1",
            "quarantined_at": datetime.now(timezone.utc).isoformat(),
            "reason_code": reason_code,
            "source_path": source_path,
            "record_offset": record_offset,
            "detail": sanitize_reason(detail),
            "payload_sha256": payload_sha256,
            "native_schema_id": native_schema_id,
            "occurred_at": occurred_at.astimezone(timezone.utc).isoformat() if occurred_at else None,
        }
        with self._path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
        return record
