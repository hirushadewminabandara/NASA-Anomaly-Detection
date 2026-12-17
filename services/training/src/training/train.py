"""Training loop: device selection, seeding, checkpointing, JSON metrics.

Requires torch (optional ``train`` extra). Every entry point calls
``_require_torch()`` so a missing torch raises an explicit, actionable error.
Synthetic data only (D1); no real training has been performed.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import datasets, losses, metrics, models


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def _iter_batches(n: int, batch_size: int, rng: np.random.Generator):
    idx = rng.permutation(n)
    for i in range(0, n, batch_size):
        yield idx[i:i + batch_size]


def save_checkpoint(model, path: str | Path, extra: dict[str, Any] | None = None) -> Path:
    torch = models._require_torch()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"state_dict": model.state_dict(), "extra": extra or {}}
    torch.save(payload, path)
    return path


def train_real_bogus(cfg: dict[str, Any], device: str = "auto",
                     checkpoint_path: str | Path | None = None) -> dict[str, Any]:
    """Train the ConvNeXt-style real/bogus CNN on synthetic images."""
    torch = models._require_torch()
    device = models.resolve_device(device)
    seed = int(cfg.get("seed", 20261217))
    set_seed(seed)

    dcfg = datasets.SyntheticConfig(
        n_real=int(cfg.get("n_real", 256)), n_bogus=int(cfg.get("n_bogus", 256)),
        image_size=int(cfg.get("image_size", 32)), channels=int(cfg.get("channels", 1)),
        anomaly_features=int(cfg.get("anomaly_features", 64)), seed=seed,
    )
    images, labels = datasets.generate_real_bogus(dcfg)
    model = models.build_real_bogus_cnn(cfg.get("model", {}), device=device)

    epochs = int(cfg.get("epochs", 2))
    batch_size = int(cfg.get("batch_size", 32))
    lr = float(cfg.get("learning_rate", 1e-3))
    opt = torch.optim.AdamW(model.parameters(), lr=lr,
                            weight_decay=float(cfg.get("weight_decay", 1e-4)))
    rng = np.random.default_rng(seed)
    t0 = time.time()
    last_loss = float("nan")
    for _ in range(epochs):
        model.train()
        for batch in _iter_batches(len(labels), batch_size, rng):
            xb, yb = datasets.to_torch(images[batch], labels[batch], device)
            opt.zero_grad()
            loss = losses.cross_entropy_loss(model(xb), yb)
            loss.backward()
            opt.step()
            last_loss = float(loss.item())
    elapsed = time.time() - t0

    model.eval()
    with torch.no_grad():
        logits = model(datasets.to_torch(images, labels, device)[0])
        preds = logits.argmax(dim=1).cpu().numpy()
    acc = metrics.accuracy(labels, preds)
    prf = metrics.precision_recall_f1(labels, preds, positive=1)
    result = {
        "model": "real_bogus_cnn", "device": device, "seed": seed,
        "epochs": epochs, "final_train_loss": last_loss,
        "train_accuracy": acc, "train_f1": prf["f1"], "elapsed_s": round(elapsed, 3),
        "n_samples": int(len(labels)),
    }
    if checkpoint_path is not None:
        save_checkpoint(model, checkpoint_path, extra={"result": result})
        result["checkpoint"] = str(checkpoint_path)
    return result


def train_autoencoder(cfg: dict[str, Any], device: str = "auto",
                      checkpoint_path: str | Path | None = None) -> dict[str, Any]:
    """Train the anomaly autoencoder on synthetic feature vectors."""
    torch = models._require_torch()
    device = models.resolve_device(device)
    seed = int(cfg.get("seed", 20261217))
    set_seed(seed)

    dcfg = datasets.SyntheticConfig(
        n_real=int(cfg.get("n_real", 256)), n_bogus=int(cfg.get("n_bogus", 256)),
        image_size=int(cfg.get("image_size", 32)), channels=int(cfg.get("channels", 1)),
        anomaly_features=int(cfg.get("anomaly_features", 64)), seed=seed,
    )
    features, _ = datasets.generate_anomaly_features(dcfg)
    model = models.build_anomaly_autoencoder(cfg.get("model", {}), device=device)

    epochs = int(cfg.get("epochs", 2))
    batch_size = int(cfg.get("batch_size", 32))
    lr = float(cfg.get("learning_rate", 1e-3))
    opt = torch.optim.AdamW(model.parameters(), lr=lr)
    rng = np.random.default_rng(seed)
    t0 = time.time()
    last_loss = float("nan")
    for _ in range(epochs):
        model.train()
        for batch in _iter_batches(len(features), batch_size, rng):
            xb = torch.from_numpy(features[batch]).to(device)
            opt.zero_grad()
            recon, _ = model(xb)
            loss = losses.reconstruction_mse_loss(recon, xb)
            loss.backward()
            opt.step()
            last_loss = float(loss.item())
    elapsed = time.time() - t0

    model.eval()
    with torch.no_grad():
        x = torch.from_numpy(features).to(device)
        recon, _ = model(x)
        recon_np = recon.cpu().numpy()
    rec_err = metrics.reconstruction_error(recon_np, features)
    result = {
        "model": "anomaly_autoencoder", "device": device, "seed": seed,
        "epochs": epochs, "final_train_loss": last_loss,
        "reconstruction_error": rec_err, "elapsed_s": round(elapsed, 3),
        "n_samples": int(len(features)),
    }
    if checkpoint_path is not None:
        save_checkpoint(model, checkpoint_path, extra={"result": result})
        result["checkpoint"] = str(checkpoint_path)
    return result


def run_training(config: dict[str, Any], out_dir: str | Path = "out") -> dict[str, Any]:
    """Train the requested models; write a combined metrics JSON.

    Model-config shape (bug fix, Prompt E Phase 2): the trainers
    (``train_real_bogus`` / ``train_autoencoder``) consume a FLAT model-
    hyperparameter dict via ``cfg["model"]``, but ``config.example.yaml`` nests
    them per model (``model.real_bogus`` / ``model.anomaly_autoencoder``). The
    old dispatch keyed on the nested names yet still handed the whole nested
    dict to the flat trainer, so with a nested config nothing trained correctly
    and with a flat config (what ``test_run_training_writes_metrics`` uses) the
    dispatch never fired at all. Latent until torch was installed (the loop
    tests were skip-gated). Fix: normalize to the flat shape each trainer
    expects; a nested config trains the models it names, a flat hyperparameter
    dict trains both.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    device = config.get("device", "auto")
    results: dict[str, Any] = {"device_requested": device}
    model_cfg = config.get("model", {}) or {}
    nested = any(k in model_cfg for k in
                 ("real_bogus", "anomaly_autoencoder", "vetting_mlp"))

    def _flat_model(key: str) -> dict:
        sub = model_cfg.get(key)
        return sub if isinstance(sub, dict) else model_cfg

    rb_wanted = ("real_bogus" in model_cfg) if nested else True
    ae_wanted = ("anomaly_autoencoder" in model_cfg) if nested else True
    if rb_wanted:
        ckpt = out / "checkpoints" / "real_bogus.pt"
        results["real_bogus"] = train_real_bogus(
            {**config, "model": _flat_model("real_bogus")},
            device=device, checkpoint_path=ckpt)
    if ae_wanted:
        ckpt = out / "checkpoints" / "anomaly_autoencoder.pt"
        results["anomaly_autoencoder"] = train_autoencoder(
            {**config, "model": _flat_model("anomaly_autoencoder")},
            device=device, checkpoint_path=ckpt)
    metrics_path = out / "metrics.json"
    metrics_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    results["metrics_path"] = str(metrics_path)
    return results