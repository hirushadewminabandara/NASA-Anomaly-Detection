"""Replay-file iteration and raw alert parsing."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator


class ReplayParseError(RuntimeError):
    """Malformed replay payload with enough context to quarantine safely."""

    def __init__(self, message: str, *, record_offset: int, payload_sha256: str) -> None:
        super().__init__(message)
        self.record_offset = record_offset
        self.payload_sha256 = payload_sha256


@dataclass(frozen=True)
class AlertPayload:
    record_offset: int
    payload: bytes
    payload_sha256: str
    document: Any
    error: ReplayParseError | None = None


def iter_replay_files(directory: Path | str) -> Iterator[Path]:
    """Yield replay files in a stable lexical order."""

    replay_dir = Path(directory)
    if not replay_dir.is_dir():
        raise FileNotFoundError(f"replay directory not found: {replay_dir}")
    for path in sorted(replay_dir.iterdir(), key=lambda item: item.name):
        if path.is_file() and path.suffix in {".json", ".jsonl"}:
            yield path


def iter_alert_payloads(path: Path | str) -> Iterator[AlertPayload]:
    """Yield each JSON alert packet while preserving its original bytes.

    `.json` supports one object or a top-level array. `.jsonl` yields one packet
    per non-empty line. Invalid syntax raises `ReplayParseError`; the caller is
    responsible for quarantining it without crashing the process.
    """

    file_path = Path(path)
    if file_path.suffix == ".jsonl":
        for offset, raw_line in enumerate(file_path.read_bytes().splitlines(), start=1):
            if not raw_line.strip():
                continue
            try:
                _check_size(raw_line)
                yield _parse_bytes(raw_line, offset)
            except ReplayParseError as exc:
                yield AlertPayload(
                    record_offset=offset,
                    payload=raw_line,
                    payload_sha256=hashlib.sha256(raw_line).hexdigest(),
                    document=None,
                    error=exc,
                )
        return

    raw = file_path.read_bytes()
    try:
        _check_size(raw)
        parsed = _parse_bytes(raw, 1)
    except ReplayParseError as exc:
        yield AlertPayload(
            record_offset=1,
            payload=raw,
            payload_sha256=hashlib.sha256(raw).hexdigest(),
            document=None,
            error=exc,
        )
        return
    document = parsed.document
    if isinstance(document, list):
        for offset, item in enumerate(document, start=1):
            item_bytes = json.dumps(item, separators=(",", ":"), sort_keys=True).encode("utf-8")
            try:
                _check_size(item_bytes)
            except ReplayParseError as exc:
                yield AlertPayload(
                    record_offset=offset,
                    payload=item_bytes,
                    payload_sha256=hashlib.sha256(item_bytes).hexdigest(),
                    document=None,
                    error=exc,
                )
                continue
            yield AlertPayload(
                record_offset=offset,
                payload=item_bytes,
                payload_sha256=hashlib.sha256(item_bytes).hexdigest(),
                document=item,
            )
        return
    yield parsed


def _parse_bytes(payload: bytes, offset: int) -> AlertPayload:
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReplayParseError(
            f"invalid UTF-8 or JSON: {type(exc).__name__}",
            record_offset=offset,
            payload_sha256=hashlib.sha256(payload).hexdigest(),
        ) from exc
    return AlertPayload(
        record_offset=offset,
        payload=payload,
        payload_sha256=hashlib.sha256(payload).hexdigest(),
        document=document,
    )


def _check_size(payload: bytes) -> None:
    # Parent §4.1 sets a 2 MiB default maximum decompressed Avro message. The
    # replay native packet is kept below that limit so downstream transport is
    # not silently violated.
    if len(payload) > 2 * 1024 * 1024:
        raise ReplayParseError(
            "payload exceeds 2 MiB replay limit",
            record_offset=0,
            payload_sha256=hashlib.sha256(payload).hexdigest(),
        )
