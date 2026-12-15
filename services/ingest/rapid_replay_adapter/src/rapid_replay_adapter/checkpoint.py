"""Atomic JSON checkpoint persistence for replay state."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class ReplayCheckpoint:
    version: str = "rapid-replay-checkpoint.v1"
    last_file: str | None = None
    last_record_offset: int = 0
    processed_files: list[str] = field(default_factory=list)
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def mark_record(self, file_name: str, record_offset: int) -> None:
        self.last_file = file_name
        self.last_record_offset = record_offset
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def mark_file_complete(self, file_name: str) -> None:
        if file_name not in self.processed_files:
            self.processed_files.append(file_name)
        self.updated_at = datetime.now(timezone.utc).isoformat()


class CheckpointStore:
    """Write checkpoints atomically using a temp file and rename."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def save(self, checkpoint: ReplayCheckpoint) -> dict[str, Any]:
        payload = asdict(checkpoint)
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{self._path.name}.", suffix=".tmp", dir=str(self._path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self._path)
        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise
        return payload

    def restore(self) -> ReplayCheckpoint:
        if not self._path.is_file():
            return ReplayCheckpoint()
        raw = self._path.read_text(encoding="utf-8")
        payload = json.loads(raw)
        if payload.get("version") != "rapid-replay-checkpoint.v1":
            raise ValueError("unsupported checkpoint version")
        return ReplayCheckpoint(
            last_file=payload.get("last_file"),
            last_record_offset=int(payload.get("last_record_offset", 0)),
            processed_files=list(payload.get("processed_files", [])),
            updated_at=str(payload.get("updated_at", "")),
        )

    def reset(self) -> None:
        self._path.unlink(missing_ok=True)
