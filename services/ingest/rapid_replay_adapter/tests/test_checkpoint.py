"""Atomic checkpoint persistence tests (parent §3.3 resume contract)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from rapid_replay_adapter.checkpoint import CheckpointStore, ReplayCheckpoint


def test_save_restore_round_trip(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoint.json")
    checkpoint = ReplayCheckpoint()
    checkpoint.mark_record("a.json", 3)
    checkpoint.mark_file_complete("a.json")

    payload = store.save(checkpoint)
    assert payload["version"] == "rapid-replay-checkpoint.v1"

    restored = store.restore()
    assert restored.last_file == "a.json"
    assert restored.last_record_offset == 3
    assert restored.processed_files == ["a.json"]
    assert restored.updated_at == payload["updated_at"]


def test_restore_without_file_returns_default(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoint.json")
    checkpoint = store.restore()
    assert checkpoint.last_file is None
    assert checkpoint.last_record_offset == 0
    assert checkpoint.processed_files == []


def test_save_leaves_no_temp_files(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoint.json")
    store.save(ReplayCheckpoint())
    leftovers = [path for path in tmp_path.iterdir() if path.name != "checkpoint.json"]
    assert leftovers == []


def test_reset_removes_checkpoint(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "checkpoint.json")
    store.save(ReplayCheckpoint())
    assert store.path.is_file()
    store.reset()
    assert not store.path.exists()


def test_unsupported_version_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "checkpoint.json"
    path.write_text(json.dumps({"version": "some-other-version"}), encoding="utf-8")
    store = CheckpointStore(path)
    with pytest.raises(ValueError, match="unsupported checkpoint version"):
        store.restore()


def test_failed_write_keeps_previous_checkpoint_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = CheckpointStore(tmp_path / "checkpoint.json")
    first = ReplayCheckpoint()
    first.mark_record("a.json", 1)
    store.save(first)

    def boom(source, destination):  # noqa: ANN001 - intentional fault injection
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    second = ReplayCheckpoint()
    second.mark_record("b.json", 9)
    with pytest.raises(OSError, match="disk full"):
        store.save(second)

    restored = store.restore()
    assert restored.last_file == "a.json"
    assert restored.last_record_offset == 1
    leftovers = [path for path in tmp_path.iterdir() if path.name != "checkpoint.json"]
    assert leftovers == []


def test_mark_file_complete_has_no_duplicates() -> None:
    checkpoint = ReplayCheckpoint()
    checkpoint.mark_file_complete("a.json")
    checkpoint.mark_file_complete("a.json")
    assert checkpoint.processed_files == ["a.json"]


def test_mark_record_advances_offset_and_file() -> None:
    checkpoint = ReplayCheckpoint()
    checkpoint.mark_record("a.json", 1)
    checkpoint.mark_record("a.json", 2)
    checkpoint.mark_record("b.json", 1)
    assert checkpoint.last_file == "b.json"
    assert checkpoint.last_record_offset == 1