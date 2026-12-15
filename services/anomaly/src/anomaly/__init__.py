"""ASTRA artifact + anomaly scoring scaffold (Phase 2).

Outputs are versioned scores (real_probability, ranking-only
anomaly_score, ood_score), per-score uncertainty, an embedding
reference with nearest neighbors, a canonical feature hash, a
split-conformal set for real_probability, the known_but_anomalous and
crowded_field_ambiguity flags, and priority-formula inputs C/R/U/F/E.
Failure modes (distribution shift, corrupt tensor, model mismatch)
abstain instead of emitting scores, preserving model_versions,
feature_hash (when computable) and config_hash. anomaly_score is
ranking-only and never a discovery probability (parent section 6.1).
"""

from anomaly.adapters import (
    FixtureAnomalyModel,
    FixtureInvalidError,
    FixtureModelNotFound,
    FixtureOODModel,
    FixtureRealBogusModel,
)
from anomaly.calibration import (
    CalibrationSetError,
    CalibrationPoint,
    calibrate,
    conformal_quantile,
    conformal_set,
    load_calibration_fixture,
)
from anomaly.config import AnomalyConfig, ConfigValidationError
from anomaly.embeddings import (
    EmbeddingFixtureError,
    EmbeddingRefs,
    embedding_reference_uri,
    load_embedding_fixture,
    nearest_neighbors,
)
from anomaly.engine import AnomalyEngine
from anomaly.feature_hash import (
    CanonicalizationError,
    canonical_json,
    canonical_sha256,
    compute_feature_hash,
)
from anomaly.flags import crowded_field_ambiguity, known_but_anomalous
from anomaly.interfaces import AnomalyModel, OODModel, RealBogusModel
from anomaly.models import (
    AbstainReason,
    AnomalyResult,
    ConformalResult,
    CrossmatchInput,
    DetectionInput,
    DetectionLoadError,
    EmbeddingNeighbor,
    ModelVersions,
    OODResult,
    PriorityInputsBlock,
    RealBogusResult,
    ScoreResult,
    load_detection,
)
from anomaly.priority_inputs import resolve_priority_inputs
from anomaly.scoring import ScoreContractError

__version__ = "0.1.0"

__all__ = [
    "AbstainReason",
    "AnomalyConfig",
    "AnomalyEngine",
    "AnomalyModel",
    "AnomalyResult",
    "CalibrationPoint",
    "CalibrationSetError",
    "CanonicalizationError",
    "ConformalResult",
    "ConfigValidationError",
    "CrossmatchInput",
    "DetectionInput",
    "DetectionLoadError",
    "EmbeddingFixtureError",
    "EmbeddingNeighbor",
    "EmbeddingRefs",
    "FixtureAnomalyModel",
    "FixtureInvalidError",
    "FixtureModelNotFound",
    "FixtureOODModel",
    "FixtureRealBogusModel",
    "ModelVersions",
    "OODModel",
    "OODResult",
    "PriorityInputsBlock",
    "RealBogusModel",
    "RealBogusResult",
    "ScoreContractError",
    "ScoreResult",
    "calibrate",
    "canonical_json",
    "canonical_sha256",
    "compute_feature_hash",
    "conformal_quantile",
    "conformal_set",
    "crowded_field_ambiguity",
    "embedding_reference_uri",
    "known_but_anomalous",
    "load_calibration_fixture",
    "load_detection",
    "load_embedding_fixture",
    "nearest_neighbors",
    "resolve_priority_inputs",
]