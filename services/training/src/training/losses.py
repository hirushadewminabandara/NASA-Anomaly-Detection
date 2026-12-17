"""Training objectives (torch optional).

All losses are thin, explicit wrappers so the training loop stays readable and
the objectives are auditable. Each calls ``_require_torch()`` and raises an
explicit error when torch is absent.
"""
from __future__ import annotations

from .models import _require_torch


def cross_entropy_loss(logits, labels):
    """Standard multi-class cross-entropy (real/bogus, vetting)."""
    torch = _require_torch()
    import torch.nn.functional as F
    return F.cross_entropy(logits, labels)


def reconstruction_mse_loss(recon, target):
    """Mean-squared reconstruction error (autoencoder anomaly training)."""
    torch = _require_torch()
    import torch.nn.functional as F
    return F.mse_loss(recon, target)


def weighted_cross_entropy(logits, labels, class_weights):
    """Cross-entropy with per-class weights (imbalance handling scaffold)."""
    torch = _require_torch()
    import torch.nn.functional as F
    w = torch.as_tensor(class_weights, dtype=logits.dtype, device=logits.device)
    return F.cross_entropy(logits, labels, weight=w)