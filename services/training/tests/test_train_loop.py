"""Tiny synthetic training-loop tests (skip explicitly without torch)."""
from __future__ import annotations

from pathlib import Path

import pytest

from training import train

TORCH_REASON = "torch is an optional train extra; install with: uv sync --extra train"

BASE_CFG = {
    "seed": 3, "n_real": 32, "n_bogus": 32, "image_size": 16, "channels": 1,
    "anomaly_features": 16, "epochs": 1, "batch_size": 16, "learning_rate": 1e-3,
    "weight_decay": 1e-4,
    "model": {"in_channels": 1, "width": 8, "depth": 2, "num_classes": 2,
              "in_dim": 16, "hidden": 8, "latent": 4},
}


def test_set_seed_is_deterministic():
    train.set_seed(11)
    import numpy as np
    a = np.random.rand(3)
    train.set_seed(11)
    b = np.random.rand(3)
    assert (a == b).all()


def test_train_real_bogus_tiny_run(tmp_path):
    pytest.importorskip("torch", reason=TORCH_REASON)
    ckpt = tmp_path / "rb.pt"
    result = train.train_real_bogus(BASE_CFG, device="cpu", checkpoint_path=ckpt)
    assert result["model"] == "real_bogus_cnn"
    assert result["device"] == "cpu"
    assert 0.0 <= result["train_accuracy"] <= 1.0
    assert result["final_train_loss"] == result["final_train_loss"]  # finite (not NaN)
    assert result["n_samples"] == 64
    assert ckpt.exists() and ckpt.stat().st_size > 0


def test_train_real_bogus_deterministic(tmp_path):
    pytest.importorskip("torch", reason=TORCH_REASON)
    r1 = train.train_real_bogus(BASE_CFG, device="cpu")
    r2 = train.train_real_bogus(BASE_CFG, device="cpu")
    assert r1["final_train_loss"] == r2["final_train_loss"]
    assert r1["train_accuracy"] == r2["train_accuracy"]


def test_train_autoencoder_tiny_run(tmp_path):
    pytest.importorskip("torch", reason=TORCH_REASON)
    ckpt = tmp_path / "ae.pt"
    result = train.train_autoencoder(BASE_CFG, device="cpu", checkpoint_path=ckpt)
    assert result["model"] == "anomaly_autoencoder"
    assert result["reconstruction_error"] >= 0.0
    assert result["n_samples"] == 64
    assert ckpt.exists()


def test_run_training_writes_metrics(tmp_path):
    pytest.importorskip("torch", reason=TORCH_REASON)
    cfg = dict(BASE_CFG)
    cfg["model"] = {"in_channels": 1, "width": 8, "depth": 2, "num_classes": 2,
                    "in_dim": 16, "hidden": 8, "latent": 4}
    results = train.run_training(cfg, out_dir=tmp_path)
    metrics_path = Path(results["metrics_path"])
    assert metrics_path.exists()
    assert "real_bogus" in results and "anomaly_autoencoder" in results