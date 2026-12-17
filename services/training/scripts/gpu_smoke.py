#!/usr/bin/env python
"""GPU/CPU smoke test for the ASTRA training scaffold.

Detects torch + CUDA. If a GPU is present, runs a tiny synthetic real/bogus
training on the GPU for a couple of steps and records device / time / loss.
If only CPU is available, runs the same tiny run on CPU. If torch is absent,
reports that honestly and exits non-zero (never a silent pass).

Run:  uv run --extra dev --extra train python scripts/gpu_smoke.py
  or: python scripts/gpu_smoke.py   (after installing the train extra)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

# allow running as a plain script (add src/ to the path)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from training import train  # noqa: E402

CFG = {
    "seed": 1, "n_real": 32, "n_bogus": 32, "image_size": 16, "channels": 1,
    "epochs": 2, "batch_size": 16, "learning_rate": 1e-3,
    "model": {"in_channels": 1, "width": 8, "depth": 2, "num_classes": 2},
}


def main() -> int:
    try:
        import torch
    except ImportError:
        print("GPU SMOKE: torch is NOT installed - cannot run a smoke test.")
        print("Install the optional extra: uv sync --extra dev --extra train")
        print("(torch is deliberately not a default dependency.)")
        return 2

    cuda = torch.cuda.is_available()
    device = "cuda" if cuda else "cpu"
    print(f"GPU SMOKE: torch {torch.__version__} | CUDA available: {cuda} | device: {device}")
    if cuda:
        print(f"GPU SMOKE: device name = {torch.cuda.get_device_name(0)}")
    else:
        print("GPU SMOKE: no CUDA GPU detected - running tiny CPU smoke instead.")

    t0 = time.time()
    try:
        result = train.train_real_bogus(CFG, device=device)
    except Exception as exc:  # explicit failure, never silent
        print(f"GPU SMOKE: FAILED - {type(exc).__name__}: {exc}")
        return 1
    elapsed = time.time() - t0

    print(f"GPU SMOKE: device={result['device']} "
          f"final_train_loss={result['final_train_loss']:.4f} "
          f"train_accuracy={result['train_accuracy']:.3f} "
          f"elapsed_s={elapsed:.2f} n_samples={result['n_samples']}")
    print("GPU SMOKE: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())