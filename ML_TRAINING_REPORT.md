# ML Training Report — Initial Runs on Public Datasets

## Document control

| Field | Value |
|---|---|
| Date | 2026-12-17 (UTC) |
| Scope | Prompt E Phase 2 — initial model training on acquired public datasets |
| Commit (data + loaders) | `98a866a4e34cf232acc03134f33590c4589c1f5a` |
| Status | **Initial bounded runs complete.** NOT production training; no calibration sign-off; no blind validation. |
| Companion | `PHASE2_ML_DATA_SCOPE.md` (acquisition decisions D1-D11), `services/training/data_manifest.json` |

**Honesty statement (E2/E3).** Every metric below is a real output of a real run
recorded in `ML_DATA_ROOT/artifacts/manifest.json`. Nothing is fabricated. Only
**one model trained on real acquired data** (exoplanet vetting on the Kepler KOI
table); the real/bogus CNN and the anomaly autoencoder ran on the **synthetic**
generators as bounded pipeline demos because their real corpora were not acquired;
the transient classifier was **not trained** (no corpus). Training was **CPU-only**
— see the environment note.

## 1. Environment (recorded, not assumed)

| Field | Value |
|---|---|
| torch | 2.15.0+cpu |
| torch CUDA build | None |
| `torch.cuda.is_available()` | **False** |
| device used | **cpu** |
| scikit-learn | 1.10.0 |
| seed | 20261217 (fixed; deterministic splits + seeding) |

**GPU note (E3).** The host has an NVIDIA RTX 5050 Laptop GPU (Blackwell,
sm_120), but the installed torch is the **CPU wheel** (PyPI Windows default;
`torch.version.cuda is None`). This run is therefore **CPU-only**. GPU training
would require the `cu128`/`cu129` PyTorch index plus a torch build with sm_120
kernels (torch >= 2.7 line); it was not installed this session to bound the
download, and no GPU claim is made.

## 2. Datasets (acquisition status — from data_manifest.json)

| Dataset | Source / DOI | Files | Bytes | Status |
|---|---|---|---|---|
| Kepler KOI cumulative | NASA Exoplanet Archive TAP (table `cumulative`) | cumulative.csv | 851,615 | **downloaded** (9,564 rows) |
| TESS EB catalog | archive.stsci.edu HLSP `tess-ebs` | tess_eb_cat.csv | 1,898,138 | **downloaded** (4,584 rows) |
| ZTF SNAD artefacts/nominals | Zenodo (title search) | - | - | not_acquired (record not found) |
| PLAsTiCC light curves | Zenodo 2539456 | - | - | skipped (disk < 50 GB) |
| Hourglass Roman sims | Zenodo 14262943 | - | - | skipped (disk < 50 GB) |
| OpenUniverse2024 | anonymous S3 | - | - | skipped (sampled: no) |
| ZTF DR3 SNAD anomaly | (public download) | - | - | not_acquired |

Disk policy: 26.2 GB free (< 50 GB threshold) → small-dataset-only acquisition
(`PHASE2_ML_DATA_SCOPE.md` D2). Total downloaded ~2.75 MB. **No dataset or
checkpoint is committed** (they live in `ML_DATA_ROOT`, outside the repo).

## 3. Splits (deterministic, machine-independent)

Hash-fold of each source/object id (`deterministic_split`, sha256 of
`"{seed}|{id}"`), never RNG or paths — the cross-machine determinism discipline.
Default 0.70 / 0.15 / 0.15 (train/val/calib), seed 20261217.

- **Exoplanet vetting (KOI):** n_total 7,587 (CONFIRMED 2,748 + FALSE POSITIVE
  4,839; **CANDIDATE 1,977 dropped** per the task rule) → n_train 5,291,
  n_val 1,143 (calib ~1,153). Split sha256
  `33366631361cc0225d6a597417d7cc09c611944eba4688e070613be5e94cc619`.

## 4. Models trained

| Model | Architecture | Data | Status | Epochs | Device |
|---|---|---|---|---|---|
| exoplanet_vetting | MLP 9 -> 32 -> 32 -> 2 (GELU) | **REAL** Kepler KOI | trained | 8 (best @ 5 by val AUC) | cpu |
| real_bogus | ConvNeXt-style CNN (stem + 4 depthwise-separable blocks + head), 1x32x32 -> 2 | SYNTHETIC | trained (demo) | 3 | cpu |
| anomaly_autoencoder | MLP AE 64 -> 16 -> 4 -> 16 -> 64 | SYNTHETIC | trained (demo) | 3 | cpu |
| transient_classifier | (TransitDataset -> classifier) | PLAsTiCC | **not trained** | - | - |

Best-checkpoint selection by validation AUC (vetting); fixed seed throughout.

## 5. Metrics (real outputs)

### 5.1 Exoplanet vetting — REAL Kepler KOI (the headline real-data result)

Binary vetting: `koi_disposition` FALSE POSITIVE = 0 vs CONFIRMED = 1 (CANDIDATE
dropped). 9 features: koi_period, koi_depth, koi_duration, koi_model_snr,
koi_impact, koi_steff, koi_slogg, koi_srad, koi_kepmag.

| Metric | Value |
|---|---|
| val accuracy | 0.732 |
| **val AUC (ROC)** | **0.811** |
| val macro-F1 | 0.689 |
| elapsed | 3.96 s (cpu) |

Confusion matrix (rows = truth [0 FALSE POSITIVE, 1 CONFIRMED]; cols = predicted):

|  | pred FP | pred CONFIRMED |
|---|---|---|
| **truth FALSE POSITIVE** | 632 | 122 |
| **truth CONFIRMED** | 184 | 205 |

Interpretation: on held-out real KOI data the scaffold MLP separates confirmed
planets from false positives at AUC 0.811. This is a **baseline scaffold model**
(small MLP, 8 epochs, uncalibrated) — not a tuned, calibrated, or validated
science-grade vetting result. Class imbalance (2,748 vs 4,839) is reflected in
the confusion matrix; AUC + macro-F1 are the meaningful summaries here, not
accuracy alone.

### 5.2 Real/bogus CNN — SYNTHETIC (pipeline demo; ZTF SNAD not acquired)

| Metric | Value |
|---|---|
| train accuracy | 0.904 |
| train macro-F1 | 0.913 |
| final train loss | 0.239 |
| elapsed | 6.34 s (cpu), 512 synthetic images |

Demonstrates the ConvNeXt-style CNN + training loop run end-to-end. **Synthetic
data only** — not a real/bogus performance claim.

### 5.3 Anomaly autoencoder — SYNTHETIC (pipeline demo; PLAsTiCC not acquired)

| Metric | Value |
|---|---|
| reconstruction error | 0.891 |
| final train loss | 0.920 |
| elapsed | 0.29 s (cpu), 512 synthetic feature vectors |

Demonstrates the autoencoder + reconstruction-error path. **Synthetic data
only** — no OOD-separation claim (no real background/acquired anomaly labels).

### 5.4 Transient classifier — NOT TRAINED

PLAsTiCC was not acquired (disk policy). The `TransitDataset` loader is
implemented and offline-tested (tiny fixtures) and awaits the corpus. No metrics.

## 6. Artifacts (paths + hashes; NOT committed)

All under `E:\AI PROJECT\ml-data\artifacts\` (outside the repo):

| Model | Checkpoint | sha256 |
|---|---|---|
| exoplanet_vetting | exoplanet_vetting/vetting_mlp.pt | `4e1f5f7e1bade54569067c2d568278d1a7e2f26756a01a2478582baddbf6b250` |
| real_bogus | real_bogus/cnn.pt | `028b4f43cf045e3332a8f82eba206c22345fd15194db922e25f08e7ac72da715` |
| anomaly_autoencoder | anomaly_autoencoder/ae.pt | `8a9a9d1d19c63108f06b698d564c339e2f9613a7624aef057170a486930d05d8` |

`artifacts/manifest.json` holds the full run record (config, dataset, split hash,
metrics, checkpoint sha256, torch/device versions). Checkpoint shas vary per run
(the embedded result metadata includes elapsed time); the **split** sha256 is
deterministic.

## 7. Bugs fixed during training (surfaced by actually running torch)

The scaffold's torch paths had never executed (every torch test was skip-gated
without the `train` extra). Running real training surfaced two latent bugs, both
fixed at the root (E5) with regression coverage:

1. **`datasets.to_torch`** called `labels.long()` on a **numpy** array
   (`AttributeError`). Fixed to `torch.as_tensor(..., dtype=torch.long)`.
   Regression: `test_datasets.py::test_to_torch_bugfix_labels_dtype`. This was
   blocking the real/bogus CNN.
2. **`train.run_training`** dispatch keyed on the *nested* model names but handed
   the nested dict to the *flat*-consuming trainers, so nothing trained (and a
   flat config trained nothing at all). Fixed to normalize both shapes.
   Regression: the existing `test_train_loop.py::test_run_training_writes_metrics`
   (previously torch-skipped) now passes.

Test suite: **51 passed, 0 failed** with torch present (the 9 previously-skipped
torch tests + the new `to_torch` regression now execute). Without the `train`
extra (`uv run --extra dev`), the torch-gated tests skip explicitly.

## 8. Limitations

- **One real-data model.** Only exoplanet vetting trained on acquired real data
  (Kepler KOI). Real/bogus + autoencoder are synthetic demos; the transient
  classifier is untrained.
- **CPU-only.** No GPU run (CPU torch wheel; sm_120 needs cu128). Bounded runs.
- **Scaffold models, uncalibrated.** Small MLP/CNN/AE, few epochs, no tuning.
  The KOI AUC 0.811 is a baseline, not a production vetting result.
- **Label subset.** Vetting is binary (CONFIRMED vs FALSE POSITIVE); CANDIDATE
  dropped; TESS EB (single-class, no label column) not folded in as a third class.
- **No calibration sign-off, no blind validation.** See
  `CALIBRATION_SIGNOFF_PACKAGE.md` + `BLIND_VALIDATION_PLAN.md`.

## 9. What remains before production

1. **Acquire the missing corpora** (ZTF SNAD, PLAsTiCC, Hourglass, an OU24
   sample, the ZTF DR3 SNAD anomaly table) — disk >= 50 GB or targeted fetches.
2. **GPU training** once a cu128/sm_120 torch build is installed.
3. **Full calibration + sign-off** of every trained model.
4. **Blind validation** (`BLIND_VALIDATION_PLAN.md`) before any discovery claim.
5. **Replace the fixture adapters** in anomaly/exoplanet with the trained
   artifacts (the scaffold score-combination rule is a documented identity until
   then).

---

## 10. Addendum — exploratory analysis of the vetting model (read-only)

> **Scope.** The analyses below are exploratory, run read-only against the
> acquired Kepler KOI data (in-memory retraining; scratch scripts). They do
> **not** modify `initial_training.py`, the shipped training pipeline, or
> `artifacts/` (the recorded baseline is unchanged: val AUC 0.8114). No
> discovery claims; every number is a real output of a real run.

### 10.1 What the model learned — permutation feature importance

Permutation importance (mean validation-AUC drop when a feature is shuffled,
10 reps, seed 20261217) on the baseline vetting MLP:

| Feature | Importance (AUC drop) |
|---|---|
| **koi_depth** | **0.322** |
| koi_model_snr | 0.059 |
| koi_period | 0.037 |
| koi_duration | 0.014 |
| koi_steff | 0.009 |
| koi_srad | 0.007 |
| koi_impact | 0.003 |
| koi_kepmag | 0.001 |
| koi_slogg | 0.000 |

Transit depth dominates (~5.5x the next feature); stellar parameters are nearly
useless. Astrophysical reading: KOI false positives are dominated by eclipsing
binaries (deep events), while confirmed planets are shallower transits.
Class-conditional standardized means confirm the direction (FALSE POSITIVE
koi_depth +0.17 vs CONFIRMED -0.31). The model recovered the depth-based
vetting heuristic from data rather than from hand-coded rules.

### 10.2 What the model cannot vet — the 184 missed planets

Of the 389 confirmed planets in the validation split, the model missed 184
(false negatives) — confidently (mean P(confirmed) for missed = 0.288 vs 0.75
for caught; not a borderline case at the 0.5 cutoff). The missed planets sit at
**both extremes of transit depth**:

- **Shallow end:** missed p50 depth 213 vs caught p50 602 (and lower SNR: p50
  22.3 vs 33.6) — they resemble noise / low-SNR false positives.
- **Deep end:** missed p75-p90 depth 1253-3025 vs caught 861-1067 — they
  resemble eclipsing-binary impostors.

Largest marginal feature difference (missed vs caught, standardized): koi_kepmag
(-0.419), then stellar parameters. The depth+SNR heuristic backfires on real
planets at both extremes.

### 10.3 Improvement attempts — class weighting + epochs

| CONFIRMED weight | Epochs | val AUC | macro-F1 | FN missed | FP |
|---|---|---|---|---|---|
| 1.0 (baseline) | 8 | 0.811 | 0.689 | 184 | 122 |
| **1.5** | 8 | 0.808 | **0.726** | **119** | 171 |
| 2.0 | 8 | 0.807 | 0.715 | 137 | 160 |
| 3.0 | 8 | 0.804 | 0.600 | 277 | 63 |
| 2.0 | 15 | **0.822** | 0.571 | 305 | 33 |

- **Best macro-F1: weight 1.5** — F1 0.689 -> 0.726; missed planets 184 -> 119
  (-35%), but false alarms 122 -> 171; AUC flat. Class weighting shifts the
  decision boundary; it does not improve ranking (AUC).
- **Longer training (weight 2.0, 15 epochs)** lifts AUC to 0.822 but
  miscalibrates the 0.5 threshold (F1 drops, FN rises) — needs threshold
  calibration before use.
- **The depth-dominance pattern holds** for the best variant (koi_depth
  importance 0.325, still ~5.4x the next feature).

**Honest conclusion.** No free lunch: weighting trades false alarms for fewer
missed planets, and the depth heuristic is robust across variants. This is model
tuning on existing catalog data — **not a discovery, and not production-grade
vetting.** The recorded baseline (val AUC 0.8114) and artifacts are unchanged.