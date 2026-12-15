"""Typed input/output contracts for the artifact and anomaly scoring module.

Parent section 3.4 ("Artifact and anomaly scoring") requires: estimate
P(real), OOD/anomaly score and uncertainty; outputs are versioned scores,
embedding reference, feature hash, conformal set; failure modes are
distribution shift, corrupt tensor and GPU nondeterminism, contained by
abstaining and preserving the model/config hash, with no "anomaly
probability" conflation (parent section 6.1: anomaly_score is ranking
only, never a discovery probability).

The parent section 4.5 ``scores`` block carries real_probability,
anomaly_score, ood_score, priority and score_semantics_version. This
module's ScoreResult projects onto that block (minus ``priority``, which
is the triage module's output, not this module's). Fields the section 4.5
schema does not carry (per-score uncertainty, conformal_set for
real_probability, embedding_reference_uri, feature_hash,
known_but_anomalous, crowded_field_ambiguity, priority_inputs C/R/U/F/E)
are explicit typed outputs of this scaffold; every such gap is recorded
in TODO.md (E2 policy: record, never guess silently into a parent schema).
"""

from __future__ import annotations

import enum
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class AbstainReason(str, enum.Enum):
    """Task R6 abstention vocabulary (parent section 3.4 failure modes)."""

    CORRUPT_TENSOR = "CORRUPT_TENSOR"
    DISTRIBUTION_SHIFT = "DISTRIBUTION_SHIFT"
    MODEL_MISMATCH = "MODEL_MISMATCH"
    INSUFFICIENT_INPUT = "INSUFFICIENT_INPUT"


class DetectionLoadError(ValueError):
    """Raised when a detection fixture lacks a required field (E2: stop on
    the missing field, list every missing field at once, never guess)."""


@dataclass(frozen=True)
class ModelVersions:
    """Pinned model versions for one scoring run (parent section 4.5
    ``provenance.model_versions`` subset for this module's three models)."""

    real_bogus: str
    anomaly: str
    ood: str

    def to_dict(self) -> dict[str, str]:
        return {
            "real_bogus": self.real_bogus,
            "anomaly": self.anomaly,
            "ood": self.ood,
        }


@dataclass(frozen=True)
class RealBogusResult:
    """One model's raw output (task R1): score in 0..1, uncertainty,
    the model version that produced it, and the feature hash it was
    computed for."""

    score: float
    uncertainty: float
    model_version: str
    feature_hash: str


# AnomalyResult and OODResult share the R1 output shape; separate
# aliases keep the protocol types distinct at call sites.
AnomalyResult = RealBogusResult
OODResult = RealBogusResult


@dataclass(frozen=True)
class PriorityInputsBlock:
    """Priority-formula inputs C, R, U, F, E (parent section 3.6).

    Field-for-field mirror of ``services/triage`` models.PriorityInputs
    (class_utility, rarity, urgency, feasibility, evidence_quality - all
    float). Input A (anomaly) comes from scores.anomaly_score and is NOT
    part of this block. The parent section 4.5 schema carries no fields
    for C/R/U/F/E; this block is the upstream producer's typed output
    (task R9). Recorded in TODO.md.
    """

    class_utility: float
    rarity: float
    urgency: float
    feasibility: float
    evidence_quality: float

    def to_dict(self) -> dict[str, float]:
        return {
            "class_utility": self.class_utility,
            "rarity": self.rarity,
            "urgency": self.urgency,
            "feasibility": self.feasibility,
            "evidence_quality": self.evidence_quality,
        }


@dataclass(frozen=True)
class CrossmatchInput:
    """The subset of the services/crossmatch result this module consumes
    for the known_but_anomalous flag (task R7): only
    ``known_object_probability``. The full crossmatch contract is
    triage's input, not this module's."""

    known_object_probability: float
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class DetectionInput:
    """One detection feature vector (task R10 input contract).

    ``features`` carries cutout descriptors, mask metadata, photometric
    and light-curve features - descriptors only; this module never reads
    pixels (task SCOPE). ``crossmatch_result`` and ``local_density`` are
    optional; ``priority_inputs`` is optional (fixture-provided values
    when present, otherwise computed per priority_inputs.py).
    """

    detection_id: str
    features: dict[str, Any]
    crossmatch_result: CrossmatchInput | None = None
    local_density: float | None = None
    priority_inputs: PriorityInputsBlock | None = None


@dataclass(frozen=True)
class EmbeddingNeighbor:
    """One nearest neighbor in the fixture embedding space (task R5)."""

    feature_hash: str
    distance: float


@dataclass(frozen=True)
class ConformalResult:
    """Split-conformal output for real_probability (task R3)."""

    conformal_set: tuple[str, ...]
    quantile: float
    alpha: float


@dataclass(frozen=True)
class ScoreResult:
    """The module's emitted result (task R10 output contract).

    ``to_dict()`` projects the parent section 4.5 ``scores`` block
    subset this module owns (real_probability, anomaly_score,
    ood_score, score_semantics_version - NOT priority, which triage
    computes) plus every scaffold output. On abstain, scores are None
    and ``model_versions``/``feature_hash`` are preserved (task R6).
    """

    detection_id: str
    #: Preserved on abstain per task R6 - except CORRUPT_TENSOR, where
    #: NaN/Inf cannot enter a canonical payload (Appendix B.3) and the
    #: hash is undefined; recorded in TODO.md.
    feature_hash: str | None
    score_semantics_version: str
    model_versions: ModelVersions | None
    real_probability: float | None
    anomaly_score: float | None
    ood_score: float | None
    uncertainty: dict[str, float]
    conformal_set: tuple[str, ...] | None
    embedding_reference_uri: str | None
    neighbors: tuple[EmbeddingNeighbor, ...]
    known_but_anomalous: bool
    #: Tri-state per task R8: True when local_density exceeds the
    #: config-driven threshold, False when it does not, None when the
    #: density is unavailable. Fills triage TODO item 3 (no section 4.5
    #: field; recorded in TODO.md).
    crowded_field_ambiguity: bool | None
    priority_inputs: PriorityInputsBlock | None
    abstained: bool
    abstain_reason: AbstainReason | None
    config_hash: str | None = None
    #: Resolution source of priority_inputs: "fixture", "features" or
    #: "config" (task R9 provenance; report requirement).
    priority_input_source: str | None = None

    def to_dict(self) -> dict[str, Any]:
        scores = {
            "real_probability": self.real_probability,
            "anomaly_score": self.anomaly_score,
            "ood_score": self.ood_score,
            "score_semantics_version": self.score_semantics_version,
        }
        return {
            "detection_id": self.detection_id,
            "feature_hash": self.feature_hash,
            "scores": scores,
            "uncertainty": dict(self.uncertainty),
            "conformal_set": list(self.conformal_set) if self.conformal_set is not None else None,
            "embedding_reference_uri": self.embedding_reference_uri,
            "neighbors": [
                {"feature_hash": n.feature_hash, "distance": n.distance} for n in self.neighbors
            ],
            "model_versions": self.model_versions.to_dict() if self.model_versions else None,
            "known_but_anomalous": self.known_but_anomalous,
            "crowded_field_ambiguity": self.crowded_field_ambiguity,
            "priority_inputs": self.priority_inputs.to_dict() if self.priority_inputs else None,
            "abstained": self.abstained,
            "abstain_reason": self.abstain_reason.value if self.abstain_reason else None,
            "config_hash": self.config_hash,
            "priority_input_source": self.priority_input_source,
        }


#: Field names of the parent section 4.5 ``scores`` block this module
#: projects (priority is triage's output and is deliberately absent).
SCORES_BLOCK_FIELDS = (
    "real_probability",
    "anomaly_score",
    "ood_score",
    "score_semantics_version",
)


def _require_float(value: Any, name: str, missing: list[str]) -> float | None:
    if value is None:
        missing.append(name)
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        missing.append(f"{name} (not a number)")
        return None
    if not math.isfinite(f):
        # NaN/Inf here is a corrupt input, not a load error: the engine
        # abstains with CORRUPT_TENSOR. Only non-numeric junk is listed.
        missing.append(f"{name} (not finite)")
        return None
    return f


def _require_unit_float(value: Any, name: str, missing: list[str]) -> float | None:
    f = _require_float(value, name, missing)
    if f is not None and not (0.0 <= f <= 1.0):
        missing.append(f"{name} (expected 0..1, got {f})")
        return None
    return f


def load_detection(path: str | Path) -> DetectionInput:
    """Load and validate a detection fixture. Raises DetectionLoadError
    listing every missing or invalid required field at once (E2).

    Required: ``detection_id`` (non-empty string), ``features`` (object).
    Optional: ``crossmatch_result.known_object_probability`` (0..1),
    ``local_density`` (finite number or null), ``priority_inputs``
    (five 0..1 floats). NaN/Inf inside ``features`` load successfully
    here; the engine abstains with CORRUPT_TENSOR (task R6).
    """
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DetectionLoadError(f"{path}: invalid JSON: {exc}") from exc
    except OSError as exc:
        raise DetectionLoadError(f"{path}: cannot read detection fixture: {exc}") from exc
    if not isinstance(raw, dict):
        raise DetectionLoadError(f"{path}: detection fixture must be a JSON object")

    missing: list[str] = []
    detection_id = raw.get("detection_id")
    if not isinstance(detection_id, str) or not detection_id:
        missing.append("detection_id")
    features = raw.get("features")
    if not isinstance(features, dict):
        missing.append("features (must be an object)")

    crossmatch_raw = raw.get("crossmatch_result")
    crossmatch: CrossmatchInput | None = None
    if crossmatch_raw is not None:
        if not isinstance(crossmatch_raw, dict):
            missing.append("crossmatch_result (must be an object or null)")
        else:
            kop = _require_unit_float(
                crossmatch_raw.get("known_object_probability"),
                "crossmatch_result.known_object_probability",
                missing,
            )
            if kop is not None:
                crossmatch = CrossmatchInput(known_object_probability=kop, raw=crossmatch_raw)

    local_density = raw.get("local_density")
    if local_density is not None:
        ld = _require_float(local_density, "local_density", missing)
        if ld is not None:
            local_density = ld
        else:
            local_density = None

    prio_raw = raw.get("priority_inputs")
    priority_inputs: PriorityInputsBlock | None = None
    if prio_raw is not None:
        if not isinstance(prio_raw, dict):
            missing.append("priority_inputs (must be an object or null)")
        else:
            prio: dict[str, float] = {}
            for name in ("class_utility", "rarity", "urgency", "feasibility", "evidence_quality"):
                value = _require_unit_float(prio_raw.get(name), f"priority_inputs.{name}", missing)
                if value is not None:
                    prio[name] = value
            if len(prio) == 5:
                priority_inputs = PriorityInputsBlock(**prio)

    if missing:
        raise DetectionLoadError(
            f"{path}: missing or invalid required fields: {', '.join(missing)}"
        )

    return DetectionInput(
        detection_id=detection_id,
        features=features,
        crossmatch_result=crossmatch,
        local_density=local_density,
        priority_inputs=priority_inputs,
    )