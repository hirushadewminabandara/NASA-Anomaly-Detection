"""ScoreResult + CrossMatchResult + candidate -> triage inputs (task R2 step 7).

triage consumes two JSON formats through its OWN loaders
(``triage.models.load_candidate`` / ``triage.models.load_crossmatch`` -
called, never re-implemented):

1. the candidate record: the section 4.5 subset + Phase 1 section 4.2
   evidence-state fields + the caller-supplied priority_inputs /
   known_but_anomalous / crowded_field_ambiguity block (the triage
   models docstring: these have no section 4.5 home - the upstream
   producer of C/R/U/F/E is unresolved, triage TODO item 1). Field
   values are taken VERBATIM from the anomaly ScoreResult
   (``priority_inputs.to_dict()`` emits exactly the triage
   ``PriorityInputs`` field names).
2. the crossmatch result: ``CrossMatchResult.to_dict()`` AS-IS - triage
   performs no transformation on any of its fields (models docstring).

``status`` is ENRICHING: candidates enter triage mid-enrichment (the
triage engine's own PREVIOUS_STATE constant), and the engine validates
every emitted transition against the Phase 1 state machine before the
decision is returned.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from anomaly.models import ScoreResult
from crossmatch.engine import CrossMatchResult
from diffextract.models import DetectionRecord

from integration.bridges.diff_to_anomaly import BridgeError

#: Candidates enter triage mid-enrichment (triage engine PREVIOUS_STATE).
TRIAGE_INPUT_STATUS = "ENRICHING"


def build_triage_candidate(
    *,
    candidate_id: str,
    record: DetectionRecord,
    score_result: ScoreResult,
    evidence_hash: str,
    run_clock_iso: str,
) -> dict[str, Any]:
    """Build the triage.models.load_candidate JSON for one detection.

    Raises :class:`BridgeError` when the ScoreResult abstained or lacks
    the values triage requires (the pipeline asserts a scored run before
    calling this; documented errors, never silent zeros).
    """
    if score_result.real_probability is None or score_result.anomaly_score is None:
        raise BridgeError(
            f"{score_result.detection_id}: ScoreResult carries no scores "
            "(abstained or partial) - triage requires real_probability and "
            "anomaly_score"
        )
    priority_inputs = score_result.priority_inputs
    if priority_inputs is None:
        raise BridgeError(
            f"{score_result.detection_id}: ScoreResult carries no priority_inputs"
        )
    snr = float(record.photometry.snr) if record.photometry.snr is not None else 0.0
    return {
        "candidate_id": candidate_id,
        "assertion_version": 1,
        "status": TRIAGE_INPUT_STATUS,
        "evidence_hash": evidence_hash,
        "evidence_complete": True,
        "evidence_retry_count": 0,
        "evidence_last_attempt_at": run_clock_iso,
        "detection_summary": {
            "independent_exposures": 1,
            "snr_by_exposure": [snr],
            "combined_snr": snr,
            "quality_flags": list(record.quality_flags),
        },
        "scores": {
            "real_probability": float(score_result.real_probability),
            "anomaly_score": float(score_result.anomaly_score),
        },
        # Exact triage PriorityInputs field names (class_utility, rarity,
        # urgency, feasibility, evidence_quality) - verbatim from anomaly.
        "priority_inputs": priority_inputs.to_dict(),
        # Verbatim ScoreResult values (crowded_field_ambiguity keeps its
        # tri-state; the triage loader applies its own bool() default).
        "known_but_anomalous": score_result.known_but_anomalous,
        "crowded_field_ambiguity": score_result.crowded_field_ambiguity,
        "evidence_state": "COMPLETE",
    }


def build_triage_crossmatch(crossmatch_result: CrossMatchResult) -> dict[str, Any]:
    """CrossMatchResult.to_dict() verbatim - triage consumes the
    crossmatch contract AS-IS (no renaming, no transformation)."""
    return crossmatch_result.to_dict()


def write_json(path: str | Path, payload: dict[str, Any]) -> Path:
    """Write one triage input JSON (the sibling loaders consume their own
    format from disk - task R1)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return p
