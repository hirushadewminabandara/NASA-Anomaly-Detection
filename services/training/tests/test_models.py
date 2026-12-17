"""Model tests: pure specs run without torch; torch builds skip explicitly."""
from __future__ import annotations

import pytest

from training import models

TORCH_REASON = "torch is an optional train extra; install with: uv sync --extra train"


# --- pure-python specs (no torch) ------------------------------------------

def test_real_bogus_spec():
    spec = models.real_bogus_spec({"in_channels": 1, "width": 8, "depth": 2, "num_classes": 2})
    assert spec == {"kind": "convnext_style", "in_channels": 1, "width": 8,
                    "depth": 2, "num_classes": 2}


def test_anomaly_autoencoder_spec_defaults():
    spec = models.anomaly_autoencoder_spec({})
    assert spec["kind"] == "autoencoder" and spec["latent"] == 4


def test_vetting_mlp_spec():
    spec = models.vetting_mlp_spec({"in_dim": 8, "hidden": 4, "num_classes": 3})
    assert spec["in_dim"] == 8 and spec["num_classes"] == 3


def test_resolve_device_passthrough():
    assert models.resolve_device("cpu") == "cpu"
    assert models.resolve_device("cuda") == "cuda"


def test_resolve_device_auto_is_valid():
    assert models.resolve_device("auto") in {"cpu", "cuda", "mps"}


# --- torch builders (skip explicitly without torch) -------------------------

def test_build_real_bogus_cnn_forward():
    torch = pytest.importorskip("torch", reason=TORCH_REASON)
    model = models.build_real_bogus_cnn(
        {"in_channels": 1, "width": 8, "depth": 2, "num_classes": 2}, device="cpu")
    x = torch.randn(4, 1, 16, 16)
    out = model(x)
    assert out.shape == (4, 2)
    assert next(model.parameters()).device.type == "cpu"


def test_build_autoencoder_forward():
    torch = pytest.importorskip("torch", reason=TORCH_REASON)
    model = models.build_anomaly_autoencoder({"in_dim": 16, "hidden": 8, "latent": 4}, device="cpu")
    x = torch.randn(4, 16)
    recon, z = model(x)
    assert recon.shape == (4, 16) and z.shape == (4, 4)


def test_build_vetting_mlp_forward():
    torch = pytest.importorskip("torch", reason=TORCH_REASON)
    model = models.build_vetting_mlp({"in_dim": 8, "hidden": 4, "num_classes": 3}, device="cpu")
    out = model(__import__("torch").randn(4, 8))
    assert out.shape == (4, 3)


def test_require_torch_raises_actionable_message(monkeypatch):
    # simulate torch absent -> explicit, actionable error (never silent)
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "torch":
            raise ImportError("no torch")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError, match="uv sync --extra train"):
        models._require_torch()