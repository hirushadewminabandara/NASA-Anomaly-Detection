"""Typed input contracts for the triage policy layer.

The triage module consumes:

1. A candidate assertion record - a subset of the parent section 4.5
   ``astra.candidate.v1`` schema plus the Phase 1 section 4.2 evidence-state
   fields (``evidence_retry_count``, ``evidence_last_attempt_at``).
2. A cross-match result - consumed AS-IS from the ``services/crossmatch``
   ``CrossMatchResult.to_dict()`` contract (parent section 4.5 ``crossmatch``
   block): ``maximum_identity_tier``, ``known_object_probability``,
   ``coverage_utility``, ``required_queries_terminal``,
   ``solar_system_screen``, ``evidence_state``, ``catalog_results``.

No field is invented inside these contracts. Fields the parent section 4.5
schema does not carry (priority inputs C/R/U/F/E, ``known_but_anomalous``,
``crowded_field_ambiguity``) are explicit caller-supplied inputs; every such
gap is recorded in TODO.md (E2 policy: record, never guess silently).
"""

from __future__ import annotations

import enum
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class EvidenceState(str, enum.Enum):
    """Phase 1 section 4.2 evidence-state enum (identical to the
    services/crossmatch tiers.EvidenceState contract)."""

    COMPLETE = "COMPLETE"
    IN_PROGRESS = "IN_PROGRESS"
    RETRYING = "RETRYING"
    QUERY_FAILED = "QUERY_FAILED"
    INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
    EVIDENCE_STALE = "EVIDENCE_STALE"


class IdentityTier(str, enum.Enum):
    """Parent section 3.7 identity tiers (boundaries in Appendix B.5)."""

    NO_MATCH = "NO_MATCH"
    AMBIGUOUS = "AMBIGUOUS"
    PROBABLE = "PROBABLE"
    CONFIRMED = "CONFIRMED"


#: The only solar-system screen values services/crossmatch emits
#: (engine._solar_system_screen). Anything else is rejected, never guessed.
KNOWN_SSO_SCREENS = frozenset(
    {"SCREENED_CLEAR", "POSSIBLE_MOVING_OBJECT", "SCREENING_UNAVAILABLE"}
)


class RecordLoadError(ValueError):
    """Raised when an input record lacks a required field (E2: stop on the
    missing field, list every missing field at once, never guess)."""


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
        missing.append(f"{name} (not finite)")
        return None
    return f


def _require_unit_float(value: Any, name: str, missing: list[str]) -> float | None:
    f = _require_float(value, name, missing)
    if f is not None and not (0.0 <= f <= 1.0):
        missing.append(f"{name} (expected 0..1, got {f})")
        return None
    return f


@dataclass(frozen=True)
class DetectionSummary:
    """Parent section 4.5 ``detection_summary`` subset used by eligibility
    condition 4 (parent section 3.7) and the priority formula input A."""

    independent_exposures: int
    snr_by_exposure: tuple[float, ...]
    combined_snr: float
    quality_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoreBlock:
    """Parent section 4.5 ``scores`` subset consumed by triage."""

    real_probability: float
    anomaly_score: float


@dataclass(frozen=True)
class PriorityInputs:
    """Priority-formula inputs C, R, U, F, E (parent section 3.6).

    Input A (anomaly) comes from ``scores.anomaly_score``. The parent
    section 4.5 schema carries no fields for C/R/U/F/E - the upstream module
    that produces them is not defined in the Phase 1 documentation - so they
    are an explicit caller-supplied input block. Recorded in TODO.md.
    """

    class_utility: float
    rarity: float
    urgency: float
    feasibility: float
    evidence_quality: float


@dataclass(frozen=True)
class CandidateRecord:
    """Parsed subset of a parent section 4.5 ``astra.candidate.v1`` record
    plus Phase 1 section 4.2 evidence-state fields.

    ``known_but_anomalous`` (named by parent section 3.6, absent from the
    section 4.5 example) and ``crowded_field_ambiguity`` (named by the
    section 3.6 penalty list, absent from section 4.5) are explicit boolean
    inputs; both gaps are recorded in TODO.md.
    """

    candidate_id: str
    assertion_version: int
    status: str
    evidence_hash: str
    evidence_complete: bool
    evidence_retry_count: int
    evidence_last_attempt_at: str | None
    detection_summary: DetectionSummary
    scores: ScoreBlock
    priority_inputs: PriorityInputs
    known_but_anomalous: bool = False
    crowded_field_ambiguity: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class CrossmatchResultInput:
    """The services/crossmatch result contract, consumed as-is.

    Field names and value vocabularies are exactly those emitted by
    ``crossmatch.engine.CrossMatchResult.to_dict()``. Triage performs no
    transformation on any of these fields.
    """

    maximum_identity_tier: str
    known_object_probability: float
    coverage_utility: float
    required_queries_terminal: bool
    solar_system_screen: str
    evidence_state: str
    catalog_results: list[dict[str, Any]] | None = None
    algorithm_version: str | None = None


_REQUIRED_CANDIDATE_FIELDS = (
    "candidate_id",
    "assertion_version",
    "status",
    "evidence_hash",
    "evidence_complete",
    "evidence_retry_count",
)


def load_candidate(path: str | Path) -> CandidateRecord:
    """Load and validate a candidate record. Raises RecordLoadError listing
    every missing or invalid required field at once (E2)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RecordLoadError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise RecordLoadError(f"{path}: candidate record must be a JSON object")

    missing: list[str] = []
    for name in _REQUIRED_CANDIDATE_FIELDS:
        if raw.get(name) is None:
            missing.append(name)
    if not missing:
        try:
            _version = int(raw["assertion_version"])
            _retry = int(raw["evidence_retry_count"])
        except (TypeError, ValueError):
            missing.append("assertion_version/evidence_retry_count (not integers)")

    detection_raw = raw.get("detection_summary") or {}
    for name in ("independent_exposures", "snr_by_exposure", "combined_snr"):
        if detection_raw.get(name) is None:
            missing.append(f"detection_summary.{name}")

    scores_raw = raw.get("scores") or {}
    real_probability = _require_unit_float(
        scores_raw.get("real_probability"), "scores.real_probability", missing
    )
    anomaly_score = _require_unit_float(
        scores_raw.get("anomaly_score"), "scores.anomaly_score", missing
    )

    prio_raw = raw.get("priority_inputs") or {}
    prio: dict[str, float] = {}
    for name in ("class_utility", "rarity", "urgency", "feasibility", "evidence_quality"):
        value = _require_unit_float(prio_raw.get(name), f"priority_inputs.{name}", missing)
        if value is not None:
            prio[name] = value

    evidence_state_check = raw.get("evidence_state")
    if evidence_state_check is not None and evidence_state_check not in EvidenceState.__members__:
        missing.append(f"evidence_state (unknown value {evidence_state_check!r})")

    if missing:
        raise RecordLoadError(
            f"{path}: missing or invalid required fields: {', '.join(missing)}"
        )

    snr = tuple(float(s) for s in detection_raw["snr_by_exposure"])
    return CandidateRecord(
        candidate_id=str(raw["candidate_id"]),
        assertion_version=int(raw["assertion_version"]),
        status=str(raw["status"]),
        evidence_hash=str(raw["evidence_hash"]),
        evidence_complete=bool(raw["evidence_complete"]),
        evidence_retry_count=int(raw["evidence_retry_count"]),
        evidence_last_attempt_at=(
            str(raw["evidence_last_attempt_at"])
            if raw.get("evidence_last_attempt_at") is not None
            else None
        ),
        detection_summary=DetectionSummary(
            independent_exposures=int(detection_raw["independent_exposures"]),
            snr_by_exposure=snr,
            combined_snr=float(detection_raw["combined_snr"]),
            quality_flags=tuple(str(f) for f in (detection_raw.get("quality_flags") or ())),
        ),
        scores=ScoreBlock(
            real_probability=real_probability,  # type: ignore[arg-type]
            anomaly_score=anomaly_score,  # type: ignore[arg-type]
        ),
        priority_inputs=PriorityInputs(**prio),  # type: ignore[arg-type]
        known_but_anomalous=bool(raw.get("known_but_anomalous", False)),
        crowded_field_ambiguity=bool(raw.get("crowded_field_ambiguity", False)),
        raw=raw,
    )


def load_crossmatch(path: str | Path) -> CrossmatchResultInput:
    """Load and validate a cross-match result (services/crossmatch
    ``CrossMatchResult.to_dict()`` shape). Raises RecordLoadError listing
    every missing or invalid required field at once (E2)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RecordLoadError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise RecordLoadError(f"{path}: crossmatch result must be a JSON object")

    missing: list[str] = []
    for name in (
        "maximum_identity_tier",
        "known_object_probability",
        "coverage_utility",
        "required_queries_terminal",
        "solar_system_screen",
        "evidence_state",
    ):
        if raw.get(name) is None:
            missing.append(name)

    tier = raw.get("maximum_identity_tier")
    if tier is not None and tier not in IdentityTier.__members__:
        missing.append(f"maximum_identity_tier (unknown value {tier!r})")
    screen = raw.get("solar_system_screen")
    if screen is not None and screen not in KNOWN_SSO_SCREENS:
        missing.append(f"solar_system_screen (unknown value {screen!r})")
    ev = raw.get("evidence_state")
    if ev is not None and ev not in EvidenceState.__members__:
        missing.append(f"evidence_state (unknown value {ev!r})")

    known_p = _require_unit_float(
        raw.get("known_object_probability"), "known_object_probability", missing
    )
    coverage = _require_unit_float(raw.get("coverage_utility"), "coverage_utility", missing)

    if missing:
        raise RecordLoadError(
            f"{path}: missing or invalid required fields: {', '.join(missing)}"
        )

    return CrossmatchResultInput(
        maximum_identity_tier=str(tier),
        known_object_probability=known_p,  # type: ignore[arg-type]
        coverage_utility=coverage,  # type: ignore[arg-type]
        required_queries_terminal=bool(raw["required_queries_terminal"]),
        solar_system_screen=str(screen),
        evidence_state=str(ev),
        catalog_results=raw.get("catalog_results"),
        algorithm_version=raw.get("algorithm_version"),
    )