"""Evaluation of trained models (torch optional).

Loads a checkpoint (or accepts an in-memory model) and reports metrics on a
dataset. Requires torch for checkpoint loading / inference.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from . import datasets, metrics, models


def load_checkpoint(path: str | Path, device: str = "cpu"):
    torch = models._require_torch()
    return torch.load(Path(path), map_location=device, weights_only=False)


def evaluate_classifier(model, images: np.ndarray, labels: np.ndarray,
                        device: str = "cpu") -> dict[str, Any]:
    torch = models._require_torch()
    model.eval()
    with torch.no_grad():
        logits = model(datasets.to_torch(images, labels, device)[0])
        probs = torch.softmax(logits, dim=1)[:, 1].cpu().numpy()
        preds = logits.argmax(dim=1).cpu().numpy()
    return {
        "accuracy": metrics.accuracy(labels, preds),
        **metrics.precision_recall_f1(labels, preds, positive=1),
        "roc_auc": metrics.roc_auc(labels, probs),
        "n_samples": int(len(labels)),
    }


def evaluate_autoencoder(model, features: np.ndarray, labels: np.ndarray,
                         device: str = "cpu") -> dict[str, Any]:
    torch = models._require_torch()
    model.eval()
    with torch.no_grad():
        x = torch.from_numpy(features).to(device)
        recon, _ = model(x)
        recon_np = recon.cpu().numpy()
    scores = np.mean((recon_np - features) ** 2, axis=1)
    return {
        "reconstruction_error": metrics.reconstruction_error(recon_np, features),
        "roc_auc": metrics.roc_auc(labels, scores),
        "n_samples": int(len(labels)),
    }