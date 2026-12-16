"""Assemble the §4.5 candidate record from all module outputs (task R2 step 8).

Every §4.5 block is present, the Phase 1 §4.2 evidence-state fields sit
at top level, and the extension block carries the triage/anomaly/web-extra
fields with the exact names the modules emit. Provenance: run_id
(diffextract), model versions (anomaly), config hashes (all four modules
+ the wiring config), evidence_hash (canonical JSON of the evidence
content via anomaly's own hasher - never a second implementation).

Documented bridge decisions (compatibility report + TODO.md):
- candidate_id: UUIDv5 derived from the detection_id (parent §5.3 wants
  uuid candidate ids; the derivation is pinned in to_crossmatch).
- internal_designation: "ASTRA-2026-" + 6 digits derived from
  sha256(detection_id) - provisional; the designation tool is deferred.
- status <- TriageDecision.next_state.
- crossmatch block <- CrossMatchResult.to_dict() minus candidate_id /
  algorithm_version (algorithm_version -> extension); evidence_state is
  kept inside the block (web TODO item 4).
- provisional_classification: the provisional classifier is NOT
  implemented in Phase 1 (PHASE1_SPECIFICATION Appendix A) -> honest
  UNKNOWN/abstained placeholder.
- evidence.evidence_hash: canonical_sha256 of the documented payload.
- evidence.cutout_manifest_uri: no cutout product exists in Phase 1 ->
  documented placeholder URI (TODO.md).
- provenance.code_commit / container_digest: require a deployment
  pipeline -> documented zero placeholders (TODO.md).
- provenance.model_versions: §4.5 expects {real_bogus, anomaly,
  classifier}; anomaly emits {real_bogus, anomaly, ood} -> classifier is
  a deferred placeholder and the FULL set is kept in
  extension.model_versions (exact module names).
- review.audit_cursor <- "audit:" + first 16 hex chars of the triage
  audit event hash (§4.5 cursor format vs. event hash - documented
  mapping; the full audit event travels in the bundle).
- Phase 1 §4.2 top level: evidence_state, evidence_retry_count,
  evidence_last_attempt_at, evidence_stale_reason.
- extension: queue_tier, priority_inputs, config_hash (the web zod
  contract) plus documented extras with the exact module field names
  (feature_hash, known_but_anomalous, crowded_field_ambiguity,
  anomaly_conformal_set, priority_input_source, model_versions,
  crossmatch_algorithm_version, exploration_flag,
  triage_transition_reason, module_config_hashes).
"""

from __future__ import annotations

import hashlib
from typing import Any

from anomaly.feature_hash import canonical_sha256
from anomaly.models import ScoreResult
from crossmatch.engine import CrossMatchResult
from diffextract.models import DetectionRecord
from triage.engine import TriageDecision

#: §4.5 schema version (parent candidate record).
CANDIDATE_SCHEMA_VERSION = "astra.candidate.v1"

#: Placeholder model URI for the deferred provisional classifier.
CLASSIFIER_DEFERRED_URI = "models:/provisional-classifier/deferred"


def compute_evidence_hash(
    *,
    record: DetectionRecord,
    score_result: ScoreResult,
    crossmatch_result: CrossMatchResult,
) -> str:
    """Canonical SHA-256 over the documented evidence payload (Appendix
    B.3 canonicalization via anomaly's own hasher). Deterministic: the
    same detection + scores + crossmatch result always hash identically."""
    payload = {
        "detection_id": record.detection_id,
        "feature_hash": score_result.feature_hash,
        "detection": record.to_avro_dict(),
        "crossmatch": crossmatch_result.to_dict(),
        "scores": {
            "real_probability": score_result.real_probability,
            "anomaly_score": score_result.anomaly_score,
            "ood_score": score_result.ood_score,
        },
    }
    return canonical_sha256(payload)


def _provisional_designation(detection_id: str) -> str:
    digits = int(hashlib.sha256(detection_id.encode("utf-8")).hexdigest()[:8], 16) % 1_000_000
    return f"ASTRA-2026-{digits:06d}"


def assemble_candidate_record(
    *,
    record: DetectionRecord,
    score_result: ScoreResult,
    crossmatch_result: CrossMatchResult,
    decision: TriageDecision,
    candidate_id: str,
    run_id: str,
    evidence_hash: str,
    run_clock_iso: str,
    module_config_hashes: dict[str, str],
    integration_config_hash: str,
) -> dict[str, Any]:
    """Assemble the full §4.5 candidate record (+ §4.2 evidence fields +
    extension block) from the module outputs."""
    if score_result.real_probability is None or score_result.anomaly_score is None:
        raise ValueError(
            f"{score_result.detection_id}: abstained/partial ScoreResult cannot "
            "feed the candidate record (the pipeline asserts a scored run first)"
        )
    photo = record.photometry
    model_versions = score_result.model_versions
    xm = crossmatch_result.to_dict()

    # §4.5 crossmatch block: to_dict() minus candidate_id/algorithm_version.
    crossmatch_block = {
        key: xm[key]
        for key in (
            "maximum_identity_tier",
            "known_object_probability",
            "coverage_utility",
            "required_queries_terminal",
            "solar_system_screen",
            "evidence_state",
            "catalog_results",
        )
    }
    # Web zod contract: hypothesis/identity_tier/posterior are .optional()
    # (string | undefined) - explicit null FAILS zod. crossmatch emits
    # hypothesis: null on NO_MATCH rows; the bridge drops null-valued
    # optional keys (semantics-preserving: absent == no hypothesis).
    # Documented as gap-13 in TODO.md + the compatibility report.
    _OPTIONAL_NULLABLE_KEYS = ("hypothesis", "identity_tier", "posterior")
    crossmatch_block["catalog_results"] = [
        {
            k: v
            for k, v in row.items()
            if not (v is None and k in _OPTIONAL_NULLABLE_KEYS)
        }
        for row in crossmatch_block["catalog_results"]
    ]

    audit_event = decision.audit_event or {}
    event_hash = str(audit_event.get("event_hash") or "")

    return {
        # --- §4.5 identity + state -------------------------------------
        "schema_version": CANDIDATE_SCHEMA_VERSION,
        "candidate_id": candidate_id,
        "object_id": None,
        "assertion_version": 1,
        "internal_designation": _provisional_designation(record.detection_id),
        "status": decision.next_state,
        # --- §4.5 position ----------------------------------------------
        "position": {
            "ra_icrs_deg": float(record.ra_icrs_deg),
            "dec_icrs_deg": float(record.dec_icrs_deg),
            "covariance_arcsec2": [
                float(record.position_covariance.cov_alpha_star_arcsec2),
                float(record.position_covariance.cov_alpha_delta_arcsec2),
                float(record.position_covariance.cov_delta_arcsec2),
            ],
            "epoch_mjd_tdb": float(record.epoch_mjd_tdb),
            "healpix_nside64": int(record.healpix_nside64),
        },
        # --- §4.5 detection_summary -------------------------------------
        "detection_summary": {
            "survey": str((record.extension or {}).get("survey") or "ROMAN-SIM"),
            "filters": [photo.filter_id] if photo.filter_id else [],
            "independent_exposures": 1,
            "snr_by_exposure": [float(photo.snr)] if photo.snr is not None else [],
            "combined_snr": float(photo.snr) if photo.snr is not None else 0.0,
            "negative_residual": bool(photo.flux_njy is not None and photo.flux_njy < 0.0),
            "quality_flags": list(record.quality_flags),
        },
        # --- §4.5 crossmatch block ---------------------------------------
        "crossmatch": crossmatch_block,
        # --- §4.5 scores ---------------------------------------------------
        "scores": {
            "real_probability": float(score_result.real_probability),
            "anomaly_score": float(score_result.anomaly_score),
            "ood_score": (
                None if score_result.ood_score is None else float(score_result.ood_score)
            ),
            "priority": float(decision.priority),
            "score_semantics_version": score_result.score_semantics_version,
        },
        # --- §4.5 provisional_classification (classifier deferred) --------
        "provisional_classification": {
            "label": "UNKNOWN",
            "conformal_set": ["UNKNOWN"],
            "confidence": 0.0,
            "abstained": True,
            "model_uri": CLASSIFIER_DEFERRED_URI,
        },
        # --- §4.5 evidence -------------------------------------------------
        "evidence": {
            "evidence_hash": evidence_hash,
            "evidence_complete": bool(crossmatch_result.evidence_state == "COMPLETE"),
            "cutout_manifest_uri": f"memory://astra-evidence/{candidate_id}/cutouts.json",
            "feature_uri": record.features_uri,
            "replay_manifest_uri": record.run_manifest_uri,
        },
        # --- §4.5 provenance ----------------------------------------------
        "provenance": {
            "run_id": run_id,
            "code_commit": "0" * 40,
            "container_digest": "sha256:" + "0" * 64,
            "model_versions": {
                "real_bogus": model_versions.real_bogus,
                "anomaly": model_versions.anomaly,
                "classifier": "provisional-classifier-deferred",
            },
            "policy_version": decision.policy_version,
        },
        # --- §4.5 review ----------------------------------------------------
        "review": {
            "entity_version": 1,
            "lease_expires_at": None,
            "last_action": None,
            "audit_cursor": ("audit:" + event_hash[:16]) if event_hash else None,
        },
        # --- §4.5 timestamps --------------------------------------------------
        "created_at": run_clock_iso,
        "updated_at": run_clock_iso,
        # --- Phase 1 §4.2 evidence-state fields (top level) --------------------
        "evidence_state": crossmatch_result.evidence_state,
        "evidence_retry_count": 0,
        "evidence_last_attempt_at": run_clock_iso,
        # B.1 recovery: a stale decision carries its cap reason in the
        # record's section 4.2 evidence_stale_reason field. The stress
        # tests surfaced the hardcoded None (an EVIDENCE_STALE record
        # without its reason is internally inconsistent); the mapping uses
        # triage's own transition_reason string - never an invented value.
        "evidence_stale_reason": (
            decision.transition_reason
            if decision.next_state == "EVIDENCE_STALE"
            else None
        ),
        # --- extension block (exact module field names) ---------------------------
        "extension": {
            "queue_tier": decision.queue_tier,
            "priority_inputs": score_result.priority_inputs.to_dict()
            if score_result.priority_inputs is not None
            else None,
            "config_hash": integration_config_hash,
            "feature_hash": score_result.feature_hash,
            "known_but_anomalous": bool(score_result.known_but_anomalous),
            "crowded_field_ambiguity": score_result.crowded_field_ambiguity,
            "anomaly_conformal_set": list(score_result.conformal_set),
            "priority_input_source": score_result.priority_input_source,
            "model_versions": model_versions.to_dict(),
            "crossmatch_algorithm_version": xm.get("algorithm_version"),
            "exploration_flag": bool(decision.exploration_flag),
            "triage_transition_reason": decision.transition_reason,
            "module_config_hashes": dict(module_config_hashes),
        },
    }


