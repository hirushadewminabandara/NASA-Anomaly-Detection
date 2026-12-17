# PHASE 2 — ML Training Pipeline Scope (scaffold)

Status: **scaffold only**. No real ML training has been performed (no labeled
corpora exist). This note is the decision record for `services/training/`
(D1–D8). Read-only reference; the code + tests live under `services/training/`.

## D1 — Synthetic-only data (blocking constraint)

There are **no labeled training corpora** for ASTRA yet. Every dataset in
`services/training/src/training/datasets.py` is synthetic:

- `generate_real_bogus` — "real" images are smooth Gaussian point sources +
  read noise; "bogus" images are the same base with injected contamination
  (source halo, diffraction spike, cosmic ray, noise spike) at configurable
  rates. Labels: 1 = real, 0 = bogus.
- `generate_anomaly_features` — normal samples cluster around a centroid;
  anomalous samples are perturbed, with a strong outlier injected into ~30% of
  them. Labels: 1 = anomalous, 0 = normal.
- `RealDatasetInterface` is a **documented, unimplemented** boundary. It
  raises `NotImplementedError` on instantiation so a future real-data backend
  fails loudly rather than silently feeding synthetic data under a "real" name.

**Consequence:** all model outputs are scaffold artifacts, not calibrated
detectors. Nothing here may be used for scientific decisions until real
training + calibration sign-off (Appendix B.6) is complete.

## D2 — torch is optional (never a default dependency)

`pyproject.toml` keeps `numpy` + `pyyaml` as core dependencies. `torch` and
`scikit-learn` live in the **optional `train` extra**:

```bash
uv sync --extra dev                 # core + pytest (NO torch)
uv sync --extra dev --extra train   # + torch + scikit-learn (heavy, optional)
```

Rationale: torch is a ~2 GB download; making it a default would bloat every
install (including CI's non-training jobs) for a capability most of the
pipeline never uses. The package imports cleanly without torch; the
numpy-only paths (datasets, metrics, calibration core, manifest hashing) are
fully testable without it. Torch-dependent code calls `_require_torch()`,
which raises an **explicit, actionable** error (`uv sync --extra train`) —
never a silent failure. Tests that need torch use
`pytest.importorskip("torch", reason=...)` so they skip with a clear reason.

## D3 — Model architectures (scaffold-sized)

Three small device-aware models in `models.py`:

- **`build_real_bogus_cnn`** — ConvNeXt-style CNN: stem conv → depthwise-
  separable inverted-bottleneck blocks (LayerNorm, expand/depthwise-conv1d/
  project, GELU, residual) → global pool → linear head. Config: `in_channels`,
  `width`, `depth`, `num_classes`.
- **`build_anomaly_autoencoder`** — MLP encoder/decoder with a latent
  bottleneck; anomaly score = reconstruction error. Config: `in_dim`,
  `hidden`, `latent`.
- **`build_vetting_mlp`** — small MLP vetting classifier. Config: `in_dim`,
  `hidden`, `num_classes`.

These are **tiny by design** (fast synthetic smoke runs). They are NOT tuned
or searched for survey-grade performance. Pure-python `*_spec` helpers describe
each architecture without torch (so spec/config tests run without the extra).

## D4 — Device support (runtime detection, never assumed)

`models.resolve_device("auto")` maps to `cuda > mps > cpu` based on what is
actually available at runtime. `scripts/gpu_smoke.py` detects torch + CUDA and
runs a tiny synthetic training on the GPU if present, else on CPU, printing
device / time / loss. **No GPU claim is made by any doc** — the smoke script
reports the real device on the real machine. If torch is absent, the smoke
script reports that honestly and exits non-zero.

## D5 — Calibration (mechanics only; sign-off pending)

`calibrate.py` implements the mechanics:

- **Temperature scaling** — `fit_temperature` (numpy grid-search minimising
  NLL, Guo et al. 2017) + `apply_temperature` (torch logits).
- **Conformal prediction** — `conformal_threshold` (split-conformal rank with
  finite-sample correction) + `conformal_prediction_sets`.

There is **no real calibration corpus**, so these are unvalidated mechanics.
The **Appendix B.6 calibration sign-off remains pending** (human-only item).
Do not treat any conformal set or temperature as production-ready.

## D6 — Checkpoint / manifest format

- **Checkpoints** (`train.save_checkpoint`): torch `state_dict` + an `extra`
  metadata dict, saved via `torch.save`.
- **Manifest** (`export.compute_manifest`): JSON recording each artifact's
  `sha256` + `bytes`, the `config_sha256`, `code_version`, UTC timestamp, and
  a `manifest_sha256` over the canonical content. Manifests chain via
  `prev_manifest_sha256` (the hash of manifest N feeds manifest N+1), so a
  publication history can be verified. This is **scaffold-level provenance** —
  NOT a signed, registry-backed model publication path (a future tract).

## D7 — Relation to anomaly / exoplanet fixture adapters

The anomaly and exoplanet services currently score candidates with **fixture
adapters** (synthetic scores, not a trained model — see their TODO ledgers).
This training scaffold is the eventual replacement path: a calibrated
real/bogus + anomaly model trained here would feed real scores into those
adapters. **Documentation-only for now** — no code path in `services/training`
writes to the anomaly / exoplanet services. Wiring trained artifacts into
those adapters is a future tract gated on real training + calibration sign-off.

## D8 — What real training would require

1. **Data access** — real survey images / light curves with labels (the
   `RealDatasetInterface` backends), under the relevant data-use agreements.
2. **Labeling** — human-labeled real/bogus + vetting + anomaly labels (the
   human-only labeling work).
3. **Calibration** — a held-out calibration corpus + Appendix B.6 sign-off
   (temperature / conformal validation, reliability diagrams).
4. **Compute** — a GPU (or GPU budget) for non-tiny training; the scaffold's
   CPU-tiny runs are smoke tests, not training.
5. **Model registry / signing** — a publication path beyond the hash-chained
   manifest (D6) for production model artifacts.
6. **Validation** — blind science validation on real anomalies before any
   scientific use.

Until 1–6 are complete, `services/training/` remains a scaffold and its
outputs must not inform scientific decisions.