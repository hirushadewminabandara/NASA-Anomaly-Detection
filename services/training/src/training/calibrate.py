"""Calibration: temperature scaling + conformal prediction (scaffold; D5).

The numpy core (``fit_temperature``, ``conformal_threshold``,
``conformal_prediction_sets``) is testable WITHOUT torch. ``apply_temperature``
operates on torch logits and requires the optional extra.

There is no real calibration corpus yet, so these are mechanics only - the
Appendix B.6 calibration sign-off remains pending (TODO note 4).
"""
from __future__ import annotations

import numpy as np

from .models import _require_torch


def softmax(logits: np.ndarray) -> np.ndarray:
    z = np.asarray(logits, dtype=float)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def fit_temperature(logits: np.ndarray, labels: np.ndarray,
                    grid: np.ndarray | None = None) -> tuple[float, float]:
    """Grid-search the temperature minimising NLL (Guo et al. 2017).

    Returns ``(best_temperature, best_nll)``. numpy-only (no torch).
    """
    logits = np.asarray(logits, dtype=float)
    labels = np.asarray(labels).ravel().astype(int)
    if logits.ndim != 2 or logits.shape[0] != labels.size:
        raise ValueError("logits must be [N, C] matching labels [N]")
    if grid is None:
        grid = np.linspace(0.05, 5.0, 100)
    best_t, best_nll = 1.0, float("inf")
    n = labels.size
    for t in grid:
        probs = softmax(logits / float(t))
        nll = -float(np.mean(np.log(np.clip(probs[np.arange(n), labels], 1e-12, 1.0))))
        if nll < best_nll:
            best_t, best_nll = float(t), nll
    return best_t, best_nll


def apply_temperature(logits, temperature: float, device: str = "cpu"):
    """Scale torch logits by 1/temperature and softmax (requires torch)."""
    torch = _require_torch()
    import torch.nn.functional as F
    return F.softmax(logits / float(temperature), dim=-1)


def conformal_threshold(scores: np.ndarray, labels: np.ndarray,
                        alpha: float = 0.1) -> float:
    """Split-conformal threshold on anomaly scores (higher = more anomalous).

    Uses the (1-alpha) rank of the anomalous-class scores with the standard
    finite-sample correction. numpy-only.
    """
    scores = np.asarray(scores, dtype=float).ravel()
    labels = np.asarray(labels).ravel().astype(int)
    anom = np.sort(scores[labels == 1])
    if anom.size == 0:
        return float("nan")
    n = anom.size
    q = int(np.ceil((n + 1) * (1.0 - alpha)))
    q = min(max(q, 1), n)
    return float(anom[q - 1])


def conformal_prediction_sets(scores: np.ndarray, threshold: float) -> np.ndarray:
    """Bool mask: True where the score exceeds the conformal threshold."""
    scores = np.asarray(scores, dtype=float).ravel()
    return scores > float(threshold)