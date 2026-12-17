"""Export + manifest tests (hashing is stdlib-only; model export skips w/o torch)."""
from __future__ import annotations

import json

import pytest

from training import export

TORCH_REASON = "torch is an optional train extra; install with: uv sync --extra train"


def test_sha256_known_vector():
    # sha256 of the empty string and of "abc" (well-known vectors)
    assert export.sha256_bytes(b"") == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
    assert export.sha256_bytes(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


def test_config_sha256_deterministic():
    cfg = {"seed": 1, "model": {"width": 8}}
    m1 = export.compute_manifest([], cfg)
    m2 = export.compute_manifest([], cfg)
    assert m1["config_sha256"] == m2["config_sha256"]


def test_manifest_sha_changes_with_artifacts():
    cfg = {"seed": 1}
    m1 = export.compute_manifest([{"path": "a.pt", "sha256": "x", "bytes": 1}], cfg)
    m2 = export.compute_manifest([{"path": "a.pt", "sha256": "y", "bytes": 1}], cfg)
    assert m1["manifest_sha256"] != m2["manifest_sha256"]


def test_manifest_hash_chain_propagates():
    cfg = {"seed": 1}
    m1 = export.compute_manifest([{"path": "a.pt", "sha256": "x", "bytes": 1}], cfg)
    m2 = export.compute_manifest([{"path": "b.pt", "sha256": "z", "bytes": 2}], cfg,
                                 prev_manifest_sha256=m1["manifest_sha256"])
    assert m2["prev_manifest_sha256"] == m1["manifest_sha256"]


def test_manifest_artifacts_sorted():
    cfg = {"seed": 1}
    m = export.compute_manifest(
        [{"path": "z.pt", "sha256": "1", "bytes": 1}, {"path": "a.pt", "sha256": "2", "bytes": 2}], cfg)
    assert [a["path"] for a in m["artifacts"]] == ["a.pt", "z.pt"]


def test_write_manifest_roundtrip(tmp_path):
    cfg = {"seed": 1}
    m = export.compute_manifest([{"path": "a.pt", "sha256": "x", "bytes": 1}], cfg)
    p = export.write_manifest(m, tmp_path / "manifest.json")
    loaded = json.loads(p.read_text(encoding="utf-8"))
    assert loaded["manifest_sha256"] == m["manifest_sha256"]
    assert loaded["code_version"] == export.__version__


def test_export_model_artifact(tmp_path):
    pytest.importorskip("torch", reason=TORCH_REASON)
    from training import models
    model = models.build_vetting_mlp({"in_dim": 4, "hidden": 4, "num_classes": 2}, device="cpu")
    out = export.export_model_artifact(model, tmp_path / "vetting.pt", {"seed": 1})
    assert (tmp_path / "vetting.pt").exists()
    manifest_path = tmp_path / "vetting.manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["artifacts"][0]["path"].endswith("vetting.pt")
    assert manifest["manifest_sha256"] == out["manifest_sha256"]