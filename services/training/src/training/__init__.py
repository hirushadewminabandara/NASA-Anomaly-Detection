"""ASTRA ML training pipeline scaffold (synthetic-only).

This package is a SCAFFOLD, not a production trainer: there are no labeled
training corpora yet (PHASE2_TRAINING_SCOPE.md D1). It provides:

- ``datasets``   synthetic real/bogus images + anomaly features, with
                 documented (unimplemented) interfaces for real data;
- ``models``     small ConvNeXt-style CNN (real/bogus), autoencoder
                 (anomaly), MLP (vetting) - all device-aware, all importable
                 and testable WITHOUT torch (they skip explicitly when torch
                 is absent);
- ``losses`` / ``metrics`` / ``calibrate``  training objectives, metrics, and
                 temperature-scaling / conformal calibration;
- ``train`` / ``evaluate`` / ``export``     loop with device selection +
                 seeding + checkpointing, evaluation, and artifact + manifest
                 hashing;
- ``__main__``   ``python -m training --config config.yaml``.

torch is an OPTIONAL ``train`` extra (never a default dependency). Design
decisions and the path to real training are recorded in
PHASE2_TRAINING_SCOPE.md at the repo root.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]