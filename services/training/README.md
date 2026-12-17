# ASTRA training scaffold (`services/training`)

ML training **scaffold** for ASTRA - synthetic data only, no labeled corpora
yet. See `PHASE2_TRAINING_SCOPE.md` (repo root) for the full design record
(D1-D8) and what real training would require.

## Layout

- `src/training/datasets.py` - synthetic real/bogus images (injected
  sources / artifacts / noise) + an anomaly feature dataset; documented
  interfaces for real data (not implemented).
- `src/training/models.py` - small ConvNeXt-style CNN (real/bogus),
  autoencoder (anomaly), MLP (vetting); all device-aware.
- `src/training/losses.py`, `metrics.py`, `calibrate.py` - objectives,
  metrics, temperature-scaling / conformal calibration.
- `src/training/train.py`, `evaluate.py`, `export.py` - loop (device
  selection, seeding, checkpointing, JSON metrics), evaluation, artifact +
  manifest hashing.
- `src/training/__main__.py` - CLI.
- `tests/` - offline, CPU-tiny. Torch-dependent tests skip with an explicit
  reason when torch is absent (it is an optional extra).
- `scripts/gpu_smoke.py` - detect torch/CUDA; tiny GPU or CPU smoke run.

## Install

```bash
cd services/training
uv sync --extra dev            # core + pytest (NO torch)
uv sync --extra dev --extra train   # + torch + scikit-learn (optional, heavy)
```

torch is deliberately NOT a default dependency. The package imports and the
non-torch tests run without it.

## Run

```bash
cp config.example.yaml config.yaml
uv run --extra dev --extra train python -m training --config config.yaml
uv run --extra dev python -m pytest -q          # offline test suite
uv run --extra dev --extra train python scripts/gpu_smoke.py
```

## Honest status

- Synthetic data only; no real training has been performed.
- No GPU claim is made by this README - run `scripts/gpu_smoke.py` to detect
  the actual device on your machine.
- Checkpoints / manifests are scaffold artifacts (hash-chained manifest),
  not calibrated models. Appendix B.6 calibration sign-off is still pending.