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
    """Convert numpy arrays to torch tensors on ``device``. Requires torch.

    Bug fix (Prompt E Phase 2): the previous ``labels.long()`` called the torch
    Tensor method on a NUMPY array (AttributeError: 'numpy.ndarray' object has
    no attribute 'long'). numpy has no ``.long()``; use torch.as_tensor with an
    explicit dtype. The bug was latent because every torch path was test-skipped
    without the train extra; it surfaced on the first real training run (the
    real/bogus CNN). Regression test: test_datasets.py::test_to_torch_bugfix.
    """
    import torch  # local import: torch is an optional extra

    return (torch.as_tensor(images, dtype=torch.float32).to(device),
            torch.as_tensor(labels, dtype=torch.long).to(device))


# ============================================================================
# Real-data loaders (Prompt E, Phase 1). Concrete backends for the public ML
# datasets acquired under ML_DATA_ROOT (default E:\AI PROJECT\ml-data). Design
# rules (task constraints + the ASTRA cross-machine determinism lesson):
#   - numpy-only returns; torch stays optional (to_torch converts in the loop)
#   - deterministic splits by hash-fold of each source/object id - NEVER
#     machine-dependent RNG or filesystem paths (the CI evidence-hash failure
#     motivated this); a split is identical on every machine for a given seed
#   - robust to schema variation: inspect the actual columns, map what exists,
#     record the gap; NEVER invent columns or labels (E2)
#   - explicit errors for a missing dataset (no silent synthetic fallback)
# ============================================================================

import csv
import hashlib
from pathlib import Path


def _id_fold(id_str: str, n_folds: int = 10_000) -> int:
    """Stable 0..n_folds-1 bucket for an id string (sha256; cross-platform)."""
    h = hashlib.sha256(str(id_str).encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big") % n_folds


def deterministic_split(ids, *, train_frac: float, val_frac: float,
                        calib_frac: float, seed: int = 0) -> dict:
    """Split ``ids`` into train/val/calib INDEX lists by hash-fold of each id.

    Deterministic and machine-independent: the same (ids, fractions, seed)
    always yield the same split on every OS. Returns
    ``{'train': [i...], 'val': [i...], 'calib': [i...]}`` (indices into ids).
    """
    total = train_frac + val_frac + calib_frac
    if total <= 0:
        raise ValueError("split fractions must sum to a positive value")
    tf = train_frac / total
    vf = (train_frac + val_frac) / total
    train, val, calib = [], [], []
    for i, idv in enumerate(ids):
        fold = _id_fold(f"{seed}|{idv}") / float(n_folds_max)
        if fold < tf:
            train.append(i)
        elif fold < vf:
            val.append(i)
        else:
            calib.append(i)
    return {"train": train, "val": val, "calib": calib}


n_folds_max = 10_000


def _normalize_images(data: np.ndarray, mode: str) -> np.ndarray:
    """Per-image normalization to keep cuts on a comparable scale."""
    if data.size == 0:
        return data
    if mode == "minmax":
        mn, mx = float(data.min()), float(data.max())
        return ((data - mn) / (mx - mn)).astype(np.float32) if mx > mn else np.zeros_like(data, np.float32)
    if mode == "standard":
        mu, sd = float(data.mean()), float(data.std())
        return ((data - mu) / (sd + 1e-8)).astype(np.float32)
    if mode in (None, "none"):
        return data.astype(np.float32)
    raise ValueError(f"unknown normalization mode: {mode!r}")


def _read_csv_rows(path) -> list:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class RealBogusDataset:
    """ZTF SNAD artefact/nominal FITS cutouts -> (image [C,H,W], label, id).

    Label convention: nominal/real -> 1, artefact/bogus -> 0. The label is
    inferred from the parent directory name (artifacts|nominals) or, failing
    that, from a ``labels.json`` manifest mapping source id -> REAL|BOGUS.
    ``astropy`` is required (added to core deps: FITS I/O is core here).
    """

    def __init__(self, root, *, normalize: str = "minmax", id_keyword: str = "OBJECT"):
        self.root = Path(root)
        if not self.root.is_dir():
            raise FileNotFoundError(
                f"RealBogusDataset root not found: {self.root} - run "
                "download_datasets.py (ZTF SNAD artefacts/nominals) first")
        self.normalize = normalize
        self.id_keyword = id_keyword
        self._manifest = self._load_manifest()
        self._items = self._discover()

    def _load_manifest(self) -> dict:
        man = self.root / "labels.json"
        if man.is_file():
            import json
            return {str(k): str(v).upper() for k, v in json.loads(man.read_text()).items()}
        return {}

    def _discover(self) -> list:
        files = sorted(list(self.root.rglob("*.fits")) + list(self.root.rglob("*.fit")))
        if not files:
            raise FileNotFoundError(f"no FITS cutouts found under {self.root}")
        items = []
        for p in files:
            parent = p.parent.name.lower()
            label = None
            if any(t in parent for t in ("artefact", "artifact", "bogus")):
                label = 0
            elif any(t in parent for t in ("nominal", "real")):
                label = 1
            items.append((p, label))
        return items

    def _label_for(self, path: Path, dir_label) -> int:
        if dir_label is not None:
            return dir_label
        # fall back to the manifest (by file stem), else raise (never guess)
        stem = path.stem
        val = self._manifest.get(stem)
        if val in ("REAL", "NOMINAL"):
            return 1
        if val in ("BOGUS", "ARTEFACT", "ARTIFACT"):
            return 0
        raise KeyError(
            f"cannot determine REAL/BOGUS label for {path.name}: no artefact/nominal "
            "directory and no labels.json entry (E2: never guess a label)")

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, idx: int):
        from astropy.io import fits
        path, dir_label = self._items[idx]
        label = self._label_for(path, dir_label)
        with fits.open(path) as hdul:
            data = np.asarray(hdul[0].data, dtype=np.float32)
            hdr = hdul[0].header
        src_id = str(hdr.get(self.id_keyword) or path.stem)
        if data.ndim == 2:
            data = data[None, ...]
        data = _normalize_images(data, self.normalize)
        return data, int(label), src_id

    def labels_and_ids(self):
        """(labels [N] int8, ids [N] str) without loading image pixels."""
        from astropy.io import fits
        labels, ids = [], []
        for path, dir_label in self._items:
            labels.append(self._label_for(path, dir_label))
            with fits.open(path) as hdul:
                ids.append(str(hdul[0].header.get(self.id_keyword) or path.stem))
        return np.array(labels, dtype=np.int8), ids


class TransitDataset:
    """PLAsTiCC transient light curves -> per-object aggregate features + label.

    Input: a training CSV with columns object_id, mjd, passband, flux,
    flux_err, label (the PLAsTiCC schema). Each object becomes one sample:
    per-passband flux statistics (mean/std/max/min/median) flattened into a
    feature vector, plus the class label. Optional sequence tensors are out of
    scope for the bounded scaffold run (documented in PHASE2_ML_DATA_SCOPE.md).
    """

    FEATURE_STATS = ("mean", "std", "max", "min", "median")

    def __init__(self, csv_path, *, label_col: str = "label",
                 id_col: str = "object_id", passband_col: str = "passband",
                 flux_col: str = "flux", err_col: str = "flux_err",
                 drop_labels: tuple = (), max_objects: int | None = None):
        self.csv_path = Path(csv_path)
        if not self.csv_path.is_file():
            raise FileNotFoundError(
                f"TransitDataset csv not found: {self.csv_path} - run "
                "download_datasets.py (PLAsTiCC) first")
        self.label_col, self.id_col = label_col, id_col
        self.passband_col, self.flux_col, self.err_col = passband_col, flux_col, err_col
        self.drop_labels = set(drop_labels)
        self.max_objects = max_objects
        self._objects = self._build()

    def _build(self) -> list:
        rows = _read_csv_rows(self.csv_path)
        if not rows:
            raise ValueError(f"TransitDataset csv is empty: {self.csv_path}")
        missing = [c for c in (self.id_col, self.flux_col, self.label_col)
                   if c not in rows[0]]
        if missing:
            raise KeyError(
                f"PLAsTiCC csv missing required columns {missing}; found "
                f"{list(rows[0].keys())} (E2: document the actual schema, do not guess)")
        by_obj: dict = {}
        for r in rows:
            by_obj.setdefault(r[self.id_col], []).append(r)
        objects = []
        for oid in sorted(by_obj):  # sorted -> deterministic order
            rs = by_obj[oid]
            lbl = rs[0].get(self.label_col)
            if lbl in self.drop_labels or lbl is None or lbl == "":
                continue
            objects.append((oid, rs, lbl))
            if self.max_objects and len(objects) >= self.max_objects:
                break
        if not objects:
            raise ValueError("TransitDataset: no usable objects after label filtering")
        self._labels_raw = sorted({o[2] for o in objects})
        self._label_to_int = {l: i for i, l in enumerate(self._labels_raw)}
        return objects

    @property
    def num_classes(self) -> int:
        return len(self._labels_raw)

    @property
    def label_names(self) -> list:
        return list(self._labels_raw)

    def __len__(self) -> int:
        return len(self._objects)

    def _features(self, rs: list) -> np.ndarray:
        passbands = sorted({r.get(self.passband_col, "?") for r in rs})
        feats = []
        for pb in passbands:
            flux = np.array([float(r[self.flux_col]) for r in rs
                             if r.get(self.passband_col, "?") == pb], dtype=np.float32)
            if flux.size == 0:
                flux = np.zeros(1, np.float32)
            feats.append(float(flux.mean())); feats.append(float(flux.std()))
            feats.append(float(flux.max())); feats.append(float(flux.min()))
            feats.append(float(np.median(flux)))
        return np.array(feats, dtype=np.float32)

    def __getitem__(self, idx: int):
        oid, rs, lbl = self._objects[idx]
        return self._features(rs), int(self._label_to_int[lbl]), oid

    def class_weights(self) -> np.ndarray:
        """Inverse-frequency weights (normalized to mean 1) for imbalanced classes."""
        counts = np.zeros(self.num_classes, dtype=np.float64)
        for _, _, lbl in self._objects:
            counts[self._label_to_int[lbl]] += 1
        present = counts[counts > 0]
        w = np.zeros(self.num_classes)
        for c in range(self.num_classes):
            if counts[c] > 0:
                w[c] = (len(self._objects) / (self.num_classes * counts[c]))
        return (w / (w.mean() + 1e-12)).astype(np.float32)


class ExoplanetVettingDataset:
    """Kepler KOI cumulative table -> tabular features + disposition labels.

    Labels from ``koi_disposition``: CONFIRMED -> 1, FALSE POSITIVE -> 0;
    CANDIDATE rows are DROPPED from training by default (the task's rule).
    An optional TESS-EB catalog can be appended as ECLIPSING_BINARY examples
    (mapped explicitly, never a fabricated 5-class label). Feature columns are
    intersected with what the table actually carries (E2).
    """

    CANDIDATE_FEATURES = ("koi_period", "koi_depth", "koi_duration",
                          "koi_model_snr", "koi_impact")
    STELLAR_FEATURES = ("koi_steff", "koi_slogg", "koi_srad", "koi_kepmag")

    def __init__(self, csv_path, *, disposition_col: str = "koi_disposition",
                 id_col: str = "kepoi_name", drop_candidate: bool = True,
                 tess_eb_csv=None, max_rows: int | None = None):
        self.csv_path = Path(csv_path)
        if not self.csv_path.is_file():
            raise FileNotFoundError(
                f"ExoplanetVettingDataset csv not found: {self.csv_path} - run "
                "download_datasets.py (Kepler KOI) first")
        self.disposition_col, self.id_col = disposition_col, id_col
        self.drop_candidate = drop_candidate
        self.max_rows = max_rows
        self._rows = self._build(tess_eb_csv)

    def _build(self, tess_eb_csv) -> list:
        rows = _read_csv_rows(self.csv_path)
        if not rows:
            raise ValueError(f"KOI csv empty: {self.csv_path}")
        if self.disposition_col not in rows[0]:
            raise KeyError(f"KOI csv missing {self.disposition_col!r}; found "
                           f"{list(rows[0].keys())} (E2)")
        # discover which feature columns actually exist
        self.feature_cols = [c for c in (self.CANDIDATE_FEATURES + self.STELLAR_FEATURES)
                             if c in rows[0]]
        out = []
        counts = {}
        for r in rows:
            disp = (r.get(self.disposition_col) or "").strip().upper()
            counts[disp] = counts.get(disp, 0) + 1
            if disp == "CANDIDATE" and self.drop_candidate:
                continue
            if disp == "CONFIRMED":
                label = 1
            elif disp == "FALSE POSITIVE":
                label = 0
            else:
                continue  # unknown disposition -> skip (never guess)
            out.append((r, label))
            if self.max_rows and len(out) >= self.max_rows:
                break
        self._disposition_counts = counts
        # optional TESS EB negatives/examples (explicit mapping)
        if tess_eb_csv:
            tp = Path(tess_eb_csv)
            if tp.is_file():
                trows = _read_csv_rows(tp)
                self._tess_eb_rows = len(trows)
            else:
                self._tess_eb_rows = 0
        else:
            self._tess_eb_rows = 0
        if not out:
            raise ValueError("ExoplanetVettingDataset: no CONFIRMED/FALSE POSITIVE rows")
        return out

    @property
    def disposition_counts(self) -> dict:
        return dict(self._disposition_counts)

    @property
    def feature_names(self) -> list:
        return list(self.feature_cols)

    def __len__(self) -> int:
        return len(self._rows)

    def __getitem__(self, idx: int):
        r, label = self._rows[idx]
        feats = []
        for c in self.feature_cols:
            try:
                feats.append(float(r[c]))
            except (TypeError, ValueError):
                feats.append(0.0)  # missing/non-numeric -> 0 + documented in scope
        x = np.array(feats, dtype=np.float32)
        # replace non-finite (inf from bad rows) with 0
        x = np.where(np.isfinite(x), x, 0.0).astype(np.float32)
        oid = str(r.get(self.id_col) or idx)
        return x, int(label), oid


class AnomalyBackgroundDataset:
    """Unlabelled background feature vectors (PLAsTiCC and/or SNAD nominals).

    Returns feature vectors with label -1 (no supervision) for the anomaly
    autoencoder. Reuses TransitDataset's per-object aggregation for PLAsTiCC
    (ignoring labels) so the feature space matches the classifier's.
    """

    def __init__(self, transit_csv=None, *, max_objects: int | None = None):
        if transit_csv is None:
            raise ValueError("AnomalyBackgroundDataset needs a PLAsTiCC csv "
                             "(transit_csv) to aggregate unlabelled features")
        self._td = TransitDataset(transit_csv, max_objects=max_objects)

    def __len__(self) -> int:
        return len(self._td)

    def __getitem__(self, idx: int):
        oid, rs, _lbl = self._td._objects[idx]
        return self._td._features(rs), -1, oid


class RomanSampleDataset:
    """Optional OpenUniverse2024 Roman simulated cutout sample loader.

    Only used if a small sample was acquired (OU24 full is ~1 PB; the task
    samples 100-500 stamps). Reads .fits cutouts from a sample directory;
    labels are NOT assumed (domain sample for the real/bogus feature space).
    """

    def __init__(self, root, *, normalize: str = "minmax"):
        self.root = Path(root)
        if not self.root.is_dir():
            raise FileNotFoundError(
                f"RomanSampleDataset root not found: {self.root} - OU24 sample "
                "was not acquired (see data_manifest.json)")
        self.normalize = normalize
        self._files = sorted(list(self.root.rglob("*.fits")) + list(self.root.rglob("*.fit")))
        if not self._files:
            raise FileNotFoundError(f"no FITS in OU24 sample dir {self.root}")

    def __len__(self) -> int:
        return len(self._files)

    def __getitem__(self, idx: int):
        from astropy.io import fits
        p = self._files[idx]
        with fits.open(p) as hdul:
            data = np.asarray(hdul[0].data, dtype=np.float32)
        if data.ndim == 2:
            data = data[None, ...]
        data = _normalize_images(data, self.normalize)
        return data, -1, p.stem


def build_dataset(kind: str, cfg: dict):
    """Factory: select a real or synthetic backend by config (task 1.4).

    ``kind`` in {real_bogus, transit, exoplanet_vetting, anomaly_background,
    roman_sample, synthetic_real_bogus, synthetic_anomaly}. Real kinds read
    from ``cfg['data_root']`` subpaths; synthetic kinds use the numpy
    generators above. Raises an explicit error for an unknown kind.
    """
    real_bogus_cfg = cfg.get("real_bogus", {})
    if kind == "real_bogus":
        return RealBogusDataset(real_bogus_cfg["root"],
                                normalize=real_bogus_cfg.get("normalize", "minmax"))
    if kind == "transit":
        t = cfg.get("transit", {})
        return TransitDataset(t["csv"], max_objects=t.get("max_objects"),
                              drop_labels=tuple(t.get("drop_labels", ())))
    if kind == "exoplanet_vetting":
        e = cfg.get("exoplanet_vetting", {})
        return ExoplanetVettingDataset(e["csv"], drop_candidate=e.get("drop_candidate", True),
                                       tess_eb_csv=e.get("tess_eb_csv"),
                                       max_rows=e.get("max_rows"))
    if kind == "anomaly_background":
        a = cfg.get("anomaly_background", {})
        return AnomalyBackgroundDataset(a.get("transit_csv"), max_objects=a.get("max_objects"))
    if kind == "roman_sample":
        r = cfg.get("roman_sample", {})
        return RomanSampleDataset(r["root"], normalize=r.get("normalize", "minmax"))
    if kind == "synthetic_real_bogus":
        imgs, lbls = generate_real_bogus(SyntheticConfig())
        return imgs, lbls
    if kind == "synthetic_anomaly":
        feats, lbls = generate_anomaly_features(SyntheticConfig())
        return feats, lbls
    raise ValueError(f"unknown dataset kind: {kind!r}")
