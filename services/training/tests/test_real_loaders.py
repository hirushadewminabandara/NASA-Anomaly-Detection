"""Offline tests for the real-data loaders (Prompt E, Phase 1).

Tiny local fixtures only (tmp_path); no network, no large binaries, no torch
required for the numpy paths. The synthetic-loader tests (test_datasets.py)
are untouched. astropy is used to write/read tiny FITS cutouts (it is in the
dev extra precisely so these FITS loader tests run offline).
"""
import csv

import numpy as np
import pytest
from astropy.io import fits

from training.datasets import (
    AnomalyBackgroundDataset,
    ExoplanetVettingDataset,
    RealBogusDataset,
    RomanSampleDataset,
    TransitDataset,
    build_dataset,
    deterministic_split,
)


def _write_fits(path, size=8, value=1.0, obj=None):
    data = np.full((size, size), value, dtype=np.float32)
    hdu = fits.PrimaryHDU(data)
    hdu.header["OBJECT"] = obj or path.stem
    hdu.writeto(path, overwrite=True)


@pytest.fixture
def snad_root(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "nominals").mkdir()
    for i in range(3):
        _write_fits(tmp_path / "artifacts" / f"bogus_{i}.fits", value=float(i))
        _write_fits(tmp_path / "nominals" / f"real_{i}.fits", value=float(i) + 0.5)
    return tmp_path


# ---- RealBogusDataset (ZTF SNAD FITS) ------------------------------------

def test_real_bogus_loads_images_and_labels(snad_root):
    ds = RealBogusDataset(snad_root)
    assert len(ds) == 6
    labels, ids = ds.labels_and_ids()
    assert sorted(labels.tolist()) == [0, 0, 0, 1, 1, 1]
    for idx in range(len(ds)):
        img, label, src = ds[idx]
        assert img.ndim == 3 and img.shape[0] == 1
        assert label in (0, 1)
        assert isinstance(src, str) and src


def test_real_bogus_normalization_minmax(snad_root):
    ds = RealBogusDataset(snad_root, normalize="minmax")
    img, _, _ = ds[0]
    assert float(img.min()) >= 0.0 and float(img.max()) <= 1.0


def test_real_bogus_label_from_directory(snad_root):
    ds = RealBogusDataset(snad_root)
    # artefacts dir -> 0, nominals dir -> 1
    bogus = [ds[i][1] for i in range(len(ds)) if "bogus" in ds._items[i][0].name]
    real = [ds[i][1] for i in range(len(ds)) if "real" in ds._items[i][0].name]
    assert set(bogus) == {0} and set(real) == {1}


def test_real_bogus_missing_root_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        RealBogusDataset(tmp_path / "does_not_exist")


# ---- TransitDataset (PLAsTiCC) -------------------------------------------

def _write_plasticc(path, n_obj=4, n_ep=5, bands=("g", "r", "i")):
    rows = []
    for o in range(n_obj):
        label = o % 3
        for e in range(n_ep):
            for b in bands:
                rows.append({
                    "object_id": f"obj_{o}", "mjd": str(58000 + e),
                    "passband": b, "flux": str(100.0 + o + e),
                    "flux_err": "5.0", "label": str(label),
                })
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def test_transit_features_and_labels(tmp_path):
    p = tmp_path / "train.csv"
    _write_plasticc(p)
    ds = TransitDataset(p)
    assert len(ds) == 4
    assert ds.num_classes == 3
    x, label, oid = ds[0]
    assert x.shape == (3 * len(TransitDataset.FEATURE_STATS),)  # 3 bands x 5 stats
    assert label in range(3)
    assert oid.startswith("obj_")


def test_transit_class_weights_mean_one(tmp_path):
    p = tmp_path / "train.csv"
    _write_plasticc(p)
    ds = TransitDataset(p)
    w = ds.class_weights()
    assert w.shape == (ds.num_classes,)
    assert abs(float(w.mean()) - 1.0) < 1e-5


def test_transit_missing_columns_is_explicit(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("object_id,mjd\nobj_0,58000\n", encoding="utf-8")
    with pytest.raises(KeyError):
        TransitDataset(p)


def test_transit_missing_csv_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        TransitDataset(tmp_path / "nope.csv")


# ---- ExoplanetVettingDataset (Kepler KOI) --------------------------------

def _write_koi(path):
    cols = ["kepoi_name", "koi_disposition", "koi_period", "koi_depth",
            "koi_duration", "koi_model_snr", "koi_impact", "koi_steff",
            "koi_slogg", "koi_srad", "koi_kepmag"]
    rows = [
        {"kepoi_name": "K001", "koi_disposition": "CONFIRMED", "koi_period": "3.5",
         "koi_depth": "200", "koi_duration": "2.1", "koi_model_snr": "25",
         "koi_impact": "0.01", "koi_steff": "5800", "koi_slogg": "4.4",
         "koi_srad": "1.0", "koi_kepmag": "14.2"},
        {"kepoi_name": "K002", "koi_disposition": "FALSE POSITIVE", "koi_period": "8.0",
         "koi_depth": "50", "koi_duration": "1.0", "koi_model_snr": "8",
         "koi_impact": "0.5", "koi_steff": "4000", "koi_slogg": "3.0",
         "koi_srad": "2.0", "koi_kepmag": "16.0"},
        {"kepoi_name": "K003", "koi_disposition": "CANDIDATE", "koi_period": "1.0",
         "koi_depth": "10", "koi_duration": "0.5", "koi_model_snr": "5",
         "koi_impact": "0.2", "koi_steff": "5000", "koi_slogg": "4.0",
         "koi_srad": "1.5", "koi_kepmag": "15.0"},
    ]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def test_exoplanet_vetting_labels_drop_candidate(tmp_path):
    p = tmp_path / "koi.csv"
    _write_koi(p)
    ds = ExoplanetVettingDataset(p)
    assert len(ds) == 2  # CANDIDATE dropped
    labels = sorted(ds[i][1] for i in range(len(ds)))
    assert labels == [0, 1]  # FALSE POSITIVE=0, CONFIRMED=1
    assert ds.disposition_counts.get("CANDIDATE") == 1  # counted but excluded


def test_exoplanet_vetting_feature_cols_discovered(tmp_path):
    p = tmp_path / "koi.csv"
    _write_koi(p)
    ds = ExoplanetVettingDataset(p)
    x, _, _ = ds[0]
    assert x.shape == (len(ds.feature_names),)
    assert "koi_period" in ds.feature_names


def test_exoplanet_vetting_missing_csv_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        ExoplanetVettingDataset(tmp_path / "nope.csv")


# ---- AnomalyBackgroundDataset --------------------------------------------

def test_anomaly_background_unlabelled(tmp_path):
    p = tmp_path / "train.csv"
    _write_plasticc(p)
    ds = AnomalyBackgroundDataset(p)
    assert len(ds) == 4
    x, label, oid = ds[0]
    assert label == -1  # unlabelled background
    assert x.ndim == 1


# ---- deterministic split --------------------------------------------------

def test_split_determinism_and_coverage():
    ids = [f"obj_{i}" for i in range(200)]
    kw = dict(train_frac=0.7, val_frac=0.15, calib_frac=0.15, seed=1)
    s1 = deterministic_split(ids, **kw)
    s2 = deterministic_split(ids, **kw)
    assert s1 == s2  # deterministic (and machine-independent: hash of id+seed)
    allidx = sorted(s1["train"] + s1["val"] + s1["calib"])
    assert allidx == list(range(len(ids)))  # every id in exactly one split
    assert s1["train"] and s1["val"] and s1["calib"]  # all non-empty


def test_split_is_machine_independent():
    # the split depends only on (id, seed, fractions) - no paths, no RNG state
    ids = [f"src_{i}" for i in range(50)]
    s = deterministic_split(ids, train_frac=0.6, val_frac=0.2, calib_frac=0.2, seed=7)
    # recompute by hand for one id to prove it is a pure hash function
    import hashlib
    h = hashlib.sha256(b"7|src_0").digest()
    fold = int.from_bytes(h[:8], "big") % 10_000 / 10_000.0
    expected = "train" if fold < 0.6 else ("val" if fold < 0.8 else "calib")
    idx0 = s["train"].index(0) if 0 in s["train"] else (
        s["val"].index(0) if 0 in s["val"] else s["calib"].index(0))
    split_name = "train" if 0 in s["train"] else ("val" if 0 in s["val"] else "calib")
    assert split_name == expected


# ---- factory ---------------------------------------------------------------

def test_factory_selects_real_and_synthetic(snad_root, tmp_path):
    rb = build_dataset("real_bogus", {"real_bogus": {"root": str(snad_root)}})
    assert isinstance(rb, RealBogusDataset)
    p = tmp_path / "t.csv"
    _write_plasticc(p)
    tr = build_dataset("transit", {"transit": {"csv": str(p)}})
    assert isinstance(tr, TransitDataset)
    imgs, lbls = build_dataset("synthetic_real_bogus", {})
    assert imgs.ndim == 4 and len(lbls) == len(imgs)
    with pytest.raises(ValueError):
        build_dataset("not_a_kind", {})


# ---- RomanSampleDataset (optional OU24) ----------------------------------

def test_roman_sample_missing_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        RomanSampleDataset(tmp_path / "no_ou24")


def test_roman_sample_loads(tmp_path):
    d = tmp_path / "ou24"
    d.mkdir()
    _write_fits(d / "stamp_0.fits", size=16)
    ds = RomanSampleDataset(d)
    assert len(ds) == 1
    img, label, sid = ds[0]
    assert img.ndim == 3 and label == -1