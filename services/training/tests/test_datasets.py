"""Dataset tests (numpy-only; run without torch)."""
from __future__ import annotations

import numpy as np
import pytest

from training import datasets


def _cfg(**kw):
    base = dict(n_real=24, n_bogus=24, image_size=16, channels=1,
                anomaly_features=16, seed=7)
    base.update(kw)
    return datasets.SyntheticConfig(**base)


def test_real_bogus_shapes_and_labels():
    imgs, labels = datasets.generate_real_bogus(_cfg())
    assert imgs.shape == (48, 1, 16, 16)
    assert imgs.dtype == np.float32
    assert labels.shape == (48,)
    assert set(np.unique(labels).tolist()) <= {0, 1}
    assert (labels == 1).sum() == 24 and (labels == 0).sum() == 24
    assert imgs.min() >= 0.0  # clipped, non-negative


def test_real_bogus_deterministic():
    a, la = datasets.generate_real_bogus(_cfg())
    b, lb = datasets.generate_real_bogus(_cfg())
    assert np.array_equal(a, b) and np.array_equal(la, lb)


def test_real_bogus_different_seed_differs():
    a, _ = datasets.generate_real_bogus(_cfg(seed=7))
    b, _ = datasets.generate_real_bogus(_cfg(seed=8))
    assert not np.array_equal(a, b)


def test_anomaly_features_shapes_and_labels():
    feats, labels = datasets.generate_anomaly_features(_cfg())
    assert feats.shape == (48, 16)
    assert feats.dtype == np.float32
    assert (labels == 1).sum() == 24 and (labels == 0).sum() == 24


def test_anomaly_features_deterministic():
    a, la = datasets.generate_anomaly_features(_cfg())
    b, lb = datasets.generate_anomaly_features(_cfg())
    assert np.array_equal(a, b) and np.array_equal(la, lb)


def test_real_dataset_interface_is_unimplemented():
    with pytest.raises(NotImplementedError, match="no labeled training corpora"):
        datasets.RealDatasetInterface()


def test_to_torch_requires_torch_or_converts():
    imgs, labels = datasets.generate_real_bogus(_cfg())
    torch = pytest.importorskip(
        "torch", reason="torch is an optional train extra (uv sync --extra train)")
    t_imgs, t_labels = datasets.to_torch(imgs, labels, "cpu")
    assert isinstance(t_imgs, torch.Tensor) and t_imgs.shape == (48, 1, 16, 16)
    assert t_labels.dtype == torch.long



def test_to_torch_bugfix_labels_dtype():
    """Regression (Prompt E Phase 2): to_torch called numpy.long() and raised
    AttributeError. Latent until the first real training run (every torch path
    was test-skipped without the train extra). Skips without torch, exactly
    like the other train-extra tests."""
    import pytest
    torch = pytest.importorskip(
        "torch", reason="torch is an optional train extra (uv sync --extra train)")
    import numpy as np
    from training.datasets import to_torch
    images = np.zeros((4, 1, 8, 8), dtype=np.float32)
    labels = np.array([0, 1, 0, 1], dtype=np.int8)
    imgs, lbls = to_torch(images, labels, "cpu")
    assert imgs.dtype == torch.float32 and tuple(imgs.shape) == (4, 1, 8, 8)
    assert lbls.dtype == torch.long and lbls.tolist() == [0, 1, 0, 1]
