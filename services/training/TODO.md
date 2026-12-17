# services/training - gap ledger

Scaffold gap ledger (project convention: record real gaps, never invent).
0 invented-field workarounds. Design decisions live in
PHASE2_TRAINING_SCOPE.md (repo root, D1-D8).

1. **No labeled training corpora (blocking real training).** Every dataset
   here is synthetic (D1). Real real/bogus labels, real anomaly labels, and
   real vetting labels require survey data + human labeling that does not
   exist yet. `datasets.py` exposes documented `RealDataset`-style
   interfaces that are intentionally unimplemented - filling them is a
   future tract gated on data access.
2. **torch is optional; not installed by default.** The `train` extra
   (torch, scikit-learn) is heavy and is not a default dependency. Tests
   that need torch skip with an explicit reason when it is absent. If a CI
   runner or user needs GPU training, they must install the extra
   explicitly. GPU availability is detected at runtime (scripts/gpu_smoke.py),
   never assumed.
3. **Models are scaffold-sized, not production.** The ConvNeXt-style CNN /
   autoencoder / MLP are tiny by design (fast synthetic smoke runs). They
   are NOT calibrated or tuned for survey-grade performance. Architecture
   hyperparameters (width/depth/latent) are config defaults, not results of
   any search.
4. **Calibration is temperature-scaling / conformal scaffolding only.**
   `calibrate.py` implements the mechanics (temperature scaling, conformal
   prediction sets) but there is no real calibration corpus, so the
   Appendix B.6 calibration sign-off remains pending (human-only item).
5. **Checkpoint / manifest format is scaffold-level.** `export.py` writes a
   hash-chained manifest (artifact hashes + config hash + code version). It
   is not a signed, registry-backed model publication path. Real model
   registry / signing is a future tract.
6. **No distributed / multi-GPU training.** Single-device loop only. Data
   parallelism, multi-GPU, and mixed-precision are out of scope for the
   scaffold.
7. **Relation to anomaly/exoplanet fixture adapters is documentation-only.**
   The scope note records how trained artifacts would eventually feed the
   anomaly / exoplanet fixture adapters (replacing fixture scores), but no
   code path here writes to those services.