"""ASTRA Phase 1 integration harness.

Wires the frozen science services end-to-end on real fixture data and
proves they compose (task SCOPE):

    science FITS -> diffextract -> DetectionRecord (Avro-validated)
      -> anomaly -> ScoreResult
      -> crossmatch -> CrossMatchResult
      -> triage -> TriageDecision
      -> assembled section 4.5 candidate record
      -> validated against the REAL web BFF zod schema
      -> compatibility report (boundary-by-boundary field mapping)

The harness imports the sibling engines (path dependencies in
pyproject.toml) and reads their fixtures read-only; it never modifies a
sibling module (task F1) and never re-implements sibling logic (it calls
their engines and loaders). No network, no external services, no
persistence beyond the harness's own ``out/`` directory (task R7).

Design note (task R7): the sibling contracts are frozen dataclasses with
their own strict loaders (E2-style "list every missing field at once"),
so this package uses stdlib ``dataclasses`` for its own wiring types and
does not add pydantic - there is no nested-validation surface left that
the sibling loaders do not already enforce at the boundary.
"""

from integration.config import IntegrationConfig, IntegrationConfigError, load_config
from integration.pipeline import (
    IntegrationError,
    PipelineResult,
    ZodValidationFailure,
    run_pipeline,
)

__version__ = "0.1.0"

__all__ = [
    "IntegrationConfig",
    "IntegrationConfigError",
    "IntegrationError",
    "PipelineResult",
    "ZodValidationFailure",
    "load_config",
    "run_pipeline",
    "__version__",
]
