"""Evaluation metrics (numpy-only core; no torch required).

The core metrics (accuracy, precision/recall/F1, ROC-AUC, ECE, reconstruction
error) are numpy implementations so they are testable without the optional
``train`` extra. ROC-AUC uses the rank-based (Mann-Whitney U) formulation - no
scikit-learn dependency needed.
"""
from __future__ import annotations

import numpy as np


def accuracy(labels: np.ndarray, preds: np.ndarray) -> float:
    labels = np.asarray(labels).ravel()
    preds = np.asarray(preds).ravel()
    if labels.size == 0:
        return float("nan")
    return float(np.mean(labels == preds))


def precision_recall_f1(labels: np.ndarray, preds: np.ndarray, positive: int = 1) -> dict[str, float]:
    labels = np.asarray(labels).ravel()
    preds = np.asarray(preds).ravel()
    tp = float(np.sum((preds == positive) & (labels == positive)))
    fp = float(np.sum((preds == positive) & (labels != positive)))
    fn = float(np.sum((preds != positive) & (labels == positive)))
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def roc_auc(labels: np.ndarray, scores: np.ndarray) -> float:
    """Rank-based ROC-AUC (Mann-Whitney U), handles ties via average ranks."""
    labels = np.asarray(labels).ravel().astype(int)
    scores = np.asarray(scores).ravel().astype(float)
    pos = scores[labels == 1]
    neg = scores[labels == 0]
    if pos.size == 0 or neg.size == 0:
        return float("nan")
    # average ranks across the combined sample
    all_scores = np.concatenate([pos, neg])
    order = all_scores.argsort()
    ranks = np.empty(all_scores.size, dtype=float)
    sorted_scores = all_scores[order]
    i = 0
    while i < all_scores.size:
        j = i
        while j + 1 < all_scores.size and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0  # 1-based average rank for the tie group
        ranks[order[i:j + 1]] = avg_rank
        i = j + 1
    n_pos, n_neg = pos.size, neg.size
    # sum of ranks of positives
    pos_ranks = ranks[:n_pos]
    auc = (pos_ranks.sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(auc)


def expected_calibration_error(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """ECE for binary/multi class: mean |confidence - accuracy| over bins."""
    probs = np.asarray(probs, dtype=float).ravel()
    labels = np.asarray(labels).ravel().astype(int)
    if probs.size == 0:
        return float("nan")
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = probs.size
    for b in range(n_bins):
        lo, hi = bins[b], bins[b + 1]
        mask = (probs > lo) & (probs <= hi) if b > 0 else (probs >= lo) & (probs <= hi)
        if not np.any(mask):
            continue
        bin_conf = probs[mask].mean()
        bin_acc = labels[mask].mean()
        ece += (mask.sum() / n) * abs(bin_conf - bin_acc)
    return float(ece)


def reconstruction_error(recon: np.ndarray, target: np.ndarray) -> float:
    """Mean-squared reconstruction error (anomaly score = higher is more anomalous)."""
    recon = np.asarray(recon, dtype=float)
    target = np.asarray(target, dtype=float)
    return float(np.mean((recon - target) ** 2))