#!/usr/bin/env python3
"""Initial training run on the acquired public datasets (Prompt E, Phase 2).

Honest scope (E2/E3 - never fabricate, never claim a GPU run that did not happen):

  C. exoplanet vetting MLP - REAL Kepler KOI cumulative table
       (koi_disposition CONFIRMED=1 vs FALSE POSITIVE=0; CANDIDATE dropped).
       This is the one model with a REAL acquired corpus this session.
  A. real/bogus CNN        - SYNTHETIC. The ZTF SNAD artefact/nominal corpus was
       not acquired (data_manifest.json: not_acquired), so this is a bounded
       pipeline demonstration on the synthetic generator, clearly labelled.
  D. anomaly autoencoder   - SYNTHETIC. PLAsTiCC was skipped (disk policy);
       pipeline demonstration on synthetic features, clearly labelled.
  B. transient classifier  - NOT TRAINED. PLAsTiCC corpus not acquired; the
       TransitDataset loader is implemented + offline-tested and awaits data.

Device: models.resolve_device('auto'); the actual torch.cuda.is_available() is
recorded in the manifest. The RTX 5050 (Blackwell sm_120) needs a cu128 torch
build; the PyPI Windows wheel installed here is CPU-only, so this run is CPU
unless CUDA is genuinely available (recorded, not assumed).

Artifacts + manifest.json -> ML_DATA_ROOT/artifacts/ (OUTSIDE the repo; no
checkpoint or dataset is ever committed). Usage:
    uv run --extra train python scripts/initial_training.py [--data-root PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from training import datasets, losses, models, train

SEED = 20261217
DEFAULT_DATA_ROOT = "E:/AI PROJECT/ml-data"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _split_hash(ids, splits) -> str:
    """Stable hash of the deterministic split assignment (provenance)."""
    payload = {name: [str(ids[i]) for i in sorted(idx)] for name, idx in splits.items()
               if name in ("train", "val", "calib")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def train_vetting_real(data_root: Path, device: str = "auto", *, epochs: int = 8,
                       batch_size: int = 64, lr: float = 1e-3, hidden: int = 32,
                       checkpoint_path: Path | None = None) -> dict:
    """Train the vetting MLP on the REAL Kepler KOI cumulative table."""
    import torch
    from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                                 roc_auc_score)

    device = models.resolve_device(device)
    train.set_seed(SEED)
    koi = data_root / "raw" / "kepler_koi" / "cumulative.csv"
    if not koi.is_file():
        raise FileNotFoundError(
            f"Kepler KOI csv not found: {koi} - run download_datasets.py first")
    ds = datasets.ExoplanetVettingDataset(koi)
    n = len(ds)
    X = np.stack([ds[i][0] for i in range(n)]).astype(np.float32)
    y = np.array([ds[i][1] for i in range(n)], dtype=np.int64)
    oids = [ds[i][2] for i in range(n)]
    splits = datasets.deterministic_split(oids, train_frac=0.70, val_frac=0.15,
                                          calib_frac=0.15, seed=SEED)
    tr = np.array(splits["train"], dtype=np.int64)
    va = np.array(splits["val"], dtype=np.int64)

    in_dim = int(X.shape[1])
    model = models.build_vetting_mlp({"in_dim": in_dim, "hidden": hidden,
                                      "num_classes": 2}, device=device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    Xtr = torch.from_numpy(X[tr]).to(device)
    ytr = torch.from_numpy(y[tr]).to(device)
    Xva = torch.from_numpy(X[va]).to(device)
    yva_np = y[va]

    rng = np.random.default_rng(SEED)
    t0 = time.time()
    best_auc, best_state, best_ep = -1.0, None, -1
    for ep in range(epochs):
        model.train()
        perm = rng.permutation(len(tr))
        for i in range(0, len(tr), batch_size):
            b = torch.from_numpy(perm[i:i + batch_size]).to(device)
            opt.zero_grad()
            loss = losses.cross_entropy_loss(model(Xtr[b]), ytr[b])
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            probs = torch.softmax(model(Xva), dim=1).cpu().numpy()
        auc = float(roc_auc_score(yva_np, probs[:, 1])) if len(set(yva_np.tolist())) > 1 else float("nan")
        if auc == auc and auc > best_auc:  # nan-safe
            best_auc, best_state, best_ep = auc, {k: v.detach().clone() for k, v in model.state_dict().items()}, ep
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        probs = torch.softmax(model(Xva), dim=1).cpu().numpy()
        preds = probs.argmax(1)
    res = {
        "model": "exoplanet_vetting_mlp",
        "data": "REAL kepler_koi cumulative.csv (NASA Exoplanet Archive TAP)",
        "data_status": "real",
        "device": device, "seed": SEED, "epochs": epochs, "best_epoch": best_ep,
        "n_total": int(n), "n_train": int(len(tr)), "n_val": int(len(va)),
        "in_dim": in_dim, "feature_names": ds.feature_names,
        "disposition_counts": ds.disposition_counts,
        "label_map": {"0": "FALSE POSITIVE", "1": "CONFIRMED", "dropped": "CANDIDATE"},
        "split_sha256": _split_hash(oids, splits),
        "val_accuracy": float(accuracy_score(yva_np, preds)),
        "val_auc": best_auc,
        "val_macro_f1": float(f1_score(yva_np, preds, average="macro")),
        "val_confusion_matrix": confusion_matrix(yva_np, preds).tolist(),
        "elapsed_s": round(time.time() - t0, 3),
    }
    if checkpoint_path is not None:
        train.save_checkpoint(model, checkpoint_path, extra={"result": res})
        res["checkpoint"] = str(checkpoint_path)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", default=DEFAULT_DATA_ROOT)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--skip-synthetic", action="store_true",
                    help="train only the real-data vetting model")
    args = ap.parse_args()

    import torch
    import sklearn

    data_root = Path(args.data_root)
    device = models.resolve_device(args.device)
    art = data_root / "artifacts"
    art.mkdir(parents=True, exist_ok=True)

    cuda_ok = bool(torch.cuda.is_available())
    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "torch_version": torch.__version__,
        "torch_cuda_build": torch.version.cuda,
        "cuda_available": cuda_ok,
        "device_used": device,
        "sklearn_version": sklearn.__version__,
        "seed": SEED,
        "data_root": str(data_root),
        "gpu_note": (
            "CUDA available - trained on GPU" if cuda_ok else
            "GPU hardware present (NVIDIA RTX 5050 Laptop, Blackwell sm_120) but the "
            "installed torch is the CPU wheel (PyPI Windows default; torch.version.cuda="
            f"{torch.version.cuda}). This run is CPU-only. GPU training requires the "
            "cu128/cu129 index + torch>=2.7 (sm_120 kernels); recorded per E3, not assumed."
        ),
        "models": {},
    }

    # C: REAL KOI vetting (the headline real-data result)
    ck = art / "exoplanet_vetting" / "vetting_mlp.pt"
    res_c = train_vetting_real(data_root, device=device, epochs=args.epochs,
                               checkpoint_path=ck)
    if ck.exists():
        res_c["checkpoint_sha256"] = _sha256(ck)
    manifest["models"]["exoplanet_vetting"] = res_c

    if not args.skip_synthetic:
        # A: synthetic real/bogus CNN (pipeline demo; ZTF SNAD not acquired).
        # Guarded so a demo bug can never lose the real-data vetting result.
        try:
            ckA = art / "real_bogus" / "cnn.pt"
            rA = train.train_real_bogus(
                {"model": {"in_channels": 1, "width": 32, "depth": 4, "num_classes": 2},
                 "n_real": 256, "n_bogus": 256, "image_size": 32, "channels": 1,
                 "epochs": 3, "batch_size": 32, "learning_rate": 1e-3, "seed": SEED},
                device=device, checkpoint_path=ckA)
            rA["data"] = "SYNTHETIC (ZTF SNAD corpus not acquired - bounded pipeline demo)"
            rA["data_status"] = "synthetic"
            if ckA.exists():
                rA["checkpoint_sha256"] = _sha256(ckA)
            manifest["models"]["real_bogus"] = rA
        except Exception as exc:  # noqa: BLE001 - record, keep manifest writable
            manifest["models"]["real_bogus"] = {
                "status": "error", "data_status": "synthetic",
                "error": f"{type(exc).__name__}: {exc}"}

        # D: synthetic anomaly autoencoder (pipeline demo; PLAsTiCC not acquired).
        try:
            ckD = art / "anomaly_autoencoder" / "ae.pt"
            rD = train.train_autoencoder(
                {"model": {"in_dim": 64, "hidden": 16, "latent": 4},
                 "n_real": 256, "n_bogus": 256, "anomaly_features": 64,
                 "epochs": 3, "batch_size": 32, "seed": SEED},
                device=device, checkpoint_path=ckD)
            rD["data"] = "SYNTHETIC (PLAsTiCC not acquired - bounded pipeline demo)"
            rD["data_status"] = "synthetic"
            if ckD.exists():
                rD["checkpoint_sha256"] = _sha256(ckD)
            manifest["models"]["anomaly_autoencoder"] = rD
        except Exception as exc:  # noqa: BLE001
            manifest["models"]["anomaly_autoencoder"] = {
                "status": "error", "data_status": "synthetic",
                "error": f"{type(exc).__name__}: {exc}"}

    # B: not trained (no corpus)
    manifest["models"]["transient_classifier"] = {
        "status": "not_trained",
        "data_status": "corpus_not_acquired",
        "reason": "PLAsTiCC light curves skipped under the <50GB-free disk policy; "
                  "TransitDataset loader is implemented + offline-tested and awaits the corpus",
    }

    (art / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())