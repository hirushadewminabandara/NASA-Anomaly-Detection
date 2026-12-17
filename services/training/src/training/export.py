"""Artifact export + hash-chained manifest (scaffold; D6).

The manifest is a JSON document recording, for each exported artifact, its
sha256 + size, plus the config hash, code version, and a UTC timestamp. Each
manifest carries a ``manifest_sha256`` over its canonical content so a chain of
manifests can be verified (the hash of manifest N feeds manifest N+1's
``prev_manifest_sha256``). This is scaffold-level provenance - NOT a signed,
registry-backed publication path (TODO note 5).

Manifest hashing is numpy/stdlib-only (testable without torch); only the
``export_model_artifact`` path touches torch state dicts.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def compute_manifest(artifacts: list[dict[str, Any]], config: dict[str, Any],
                     prev_manifest_sha256: str | None = None) -> dict[str, Any]:
    """Build a manifest dict. ``artifacts``: [{path, sha256, bytes}]."""
    config_sha = sha256_bytes(json.dumps(config, sort_keys=True, default=str).encode("utf-8"))
    manifest: dict[str, Any] = {
        "code_version": __version__,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "config_sha256": config_sha,
        "artifacts": sorted(artifacts, key=lambda a: a["path"]),
        "prev_manifest_sha256": prev_manifest_sha256,
    }
    # canonical hash over the manifest content (excluding the hash field itself)
    canonical = json.dumps(manifest, sort_keys=True, default=str).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(canonical)
    return manifest


def write_manifest(manifest: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return path


def export_model_artifact(model, path: str | Path, config: dict[str, Any],
                          prev_manifest_sha256: str | None = None) -> dict[str, Any]:
    """Save a torch state dict and write a hash-chained manifest (requires torch)."""
    from .models import _require_torch
    _require_torch()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch = __import__("torch")
    torch.save(model.state_dict(), path)
    artifact = {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}
    manifest = compute_manifest([artifact], config, prev_manifest_sha256)
    manifest_path = path.with_suffix(".manifest.json")
    write_manifest(manifest, manifest_path)
    return {"artifact": str(path), "manifest": str(manifest_path), "manifest_sha256": manifest["manifest_sha256"]}