"""Synthetic real/bogus + anomaly datasets (scaffold; D1).

No labeled corpora exist yet, so every dataset here is SYNTHETIC. The
``Real*`` interfaces are documented but intentionally unimplemented - filling
them is a future tract gated on real data access (TODO note 1).

Generation is numpy-only (no torch), so the dataset tests run without the
optional ``train`` extra. Conversion to torch tensors happens in the train
loop (``to_torch``), keeping this module torch-free.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SyntheticConfig:
    n_real: int = 512
    n_bogus: int = 512
    image_size: int = 32
    channels: int = 1
    anomaly_features: int = 64
    injection_rates: dict[str, float] = field(default_factory=lambda: {
        "source_halo": 0.5,
        "diffraction_spike": 0.3,
        "cosmic_ray": 0.4,
        "noise_spike": 0.6,
    })
    seed: int = 20261217


def _gaussian_source(rng: np.random.Generator, size: int, channels: int) -> np.ndarray:
    """A smooth centrally-peaked 'real' point source + read noise."""
    img = np.zeros((channels, size, size), dtype=np.float32)
    cy = cx = (size - 1) / 2.0
    yy, xx = np.mgrid[0:size, 0:size]
    sigma = max(1.0, size / 12.0)
    profile = np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2.0 * sigma**2))
    amplitude = rng.uniform(0.5, 1.0)
    for c in range(channels):
        img[c] = amplitude * profile
    img += rng.normal(0.0, 0.02, img.shape).astype(np.float32)  # read noise
    return np.clip(img, 0.0, None)


def _inject_artifacts(img: np.ndarray, rng: np.random.Generator,
                      rates: dict[str, float]) -> np.ndarray:
    """Bogus contamination: halos / diffraction spikes / cosmic rays / noise."""
    out = img.copy()
    ch, size, _ = out.shape
    cy = cx = size // 2  # integer center (numpy indexing rejects floats)
    if rng.random() < rates.get("source_halo", 0.0):
        yy, xx = np.mgrid[0:size, 0:size]
        r = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
        halo = np.exp(-(r**2) / (2.0 * (size / 4.0) ** 2))
        for c in range(ch):
            out[c] += 0.4 * halo
    if rng.random() < rates.get("diffraction_spike", 0.0):
        for c in range(ch):
            out[c, cy, :] += 0.5
            out[c, :, cx] += 0.5
    if rng.random() < rates.get("cosmic_ray", 0.0):
        n_rays = rng.integers(1, 5)
        for _ in range(n_rays):
            y, x = rng.integers(0, size, size=2)
            out[:, y, x] += rng.uniform(0.6, 1.0)
    if rng.random() < rates.get("noise_spike", 0.0):
        out += rng.normal(0.0, 0.15, out.shape).astype(np.float32)
    return np.clip(out, 0.0, None)


def generate_real_bogus(cfg: SyntheticConfig) -> tuple[np.ndarray, np.ndarray]:
    """Return (images [N,C,H,W] float32, labels [N] int8; 1=real, 0=bogus)."""
    rng = np.random.default_rng(cfg.seed)
    images, labels = [], []
    for _ in range(cfg.n_real):
        images.append(_gaussian_source(rng, cfg.image_size, cfg.channels))
        labels.append(1)
    for _ in range(cfg.n_bogus):
        base = _gaussian_source(rng, cfg.image_size, cfg.channels)
        images.append(_inject_artifacts(base, rng, cfg.injection_rates))
        labels.append(0)
    imgs = np.stack(images).astype(np.float32)
    lbls = np.array(labels, dtype=np.int8)
    # shuffle so real/bogus are interleaved (deterministic given seed)
    perm = rng.permutation(len(lbls))
    return imgs[perm], lbls[perm]


def generate_anomaly_features(cfg: SyntheticConfig) -> tuple[np.ndarray, np.ndarray]:
    """Return (features [N,D] float32, labels [N] int8; 1=anomalous, 0=normal).

    Synthetic anomaly features: normal samples cluster around a centroid;
    anomalous samples are perturbed + a subset gets an injected outlier dim.
    """
    rng = np.random.default_rng(cfg.seed + 1)
    dim = cfg.anomaly_features
    n_normal = cfg.n_real
    n_anom = cfg.n_bogus
    centroid = rng.normal(0.0, 1.0, dim).astype(np.float32)
    normal = centroid[None, :] + rng.normal(0.0, 0.3, (n_normal, dim)).astype(np.float32)
    anomalous = centroid[None, :] + rng.normal(0.0, 0.6, (n_anom, dim)).astype(np.float32)
    # inject a strong outlier into ~30% of anomalous samples
    n_out = max(1, int(0.3 * n_anom))
    out_idx = rng.choice(n_anom, size=n_out, replace=False)
    outlier_dim = rng.integers(0, dim)
    anomalous[out_idx, outlier_dim] += rng.uniform(3.0, 6.0, size=n_out)
    features = np.concatenate([normal, anomalous], axis=0).astype(np.float32)
    labels = np.concatenate([
        np.zeros(n_normal, dtype=np.int8),
        np.ones(n_anom, dtype=np.int8),
    ])
    perm = rng.permutation(len(labels))
    return features[perm], labels[perm]


class RealDatasetInterface:
    """DOCUMENTED, UNIMPLEMENTED interface for real labeled data (TODO note 1).

    A real-data backend would implement::

        def __len__(self) -> int: ...
        def __getitem__(self, idx: int) -> tuple[np.ndarray, int]: ...
        # images [C,H,W] float32 in [0,1], label int (0=bogus, 1=real)

    It is intentionally NOT implemented: no labeled corpora exist yet. Any
    instantiation raises so a future tract fails loudly rather than silently
    feeding synthetic data under a 'real' name.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError(
            "RealDatasetInterface is a documented scaffold boundary: no labeled "
            "training corpora exist yet (PHASE2_TRAINING_SCOPE.md D1, TODO note 1). "
            "Implement a real backend gated on data access before use."
        )


def to_torch(images: np.ndarray, labels: np.ndarray, device: str = "cpu"):
    """Convert numpy arrays to torch tensors on ``device``. Requires torch."""
    import torch  # local import: torch is an optional extra

    return torch.from_numpy(images).to(device), torch.from_numpy(labels.long()).to(device)