"""E2E tests (task R5, AC1-AC4): the full chain on injected.fits, the
expected scenario outcome, the clean.fits documented path, and
determinism via the pinned hashes."""

from __future__ import annotations

import re
import json

import pytest

from integration.pipeline import run_pipeline


def test_detections(pipeline_result, ground_truth):
    """Step 1: >= 1 DetectionRecord, Avro-validated by diffextract's own
    engine.run(avsc_path=...) (a failed round-trip would have raised)."""
    assert pipeline_result.detection_count >= 1
    assert pipeline_result.detection_count == ground_truth["expected"]["n_detections"]
    assert not pipeline_result.empty
    detection = pipeline_result.bundle["detections"][0]
    assert detection["detection_id"] == ground_truth["expected"]["detection_id"]
    assert len(detection["detection_id"]) == 36  # uuid form


def test_score_result(pipeline_result, ground_truth):
    """Step 4: ScoreResult present, scored, with the scenario values."""
    score = pipeline_result.bundle["score"]
    gt = ground_truth["expected"]["score"]
    assert score["abstained"] is False
    assert score["abstain_reason"] is None
    assert score["real_probability"] == pytest.approx(gt["real_probability"])
    assert score["anomaly_score"] == pytest.approx(gt["anomaly_score"])
    assert score["ood_score"] == pytest.approx(gt["ood_score"])
    assert list(score["conformal_set"]) == gt["conformal_set"]
    assert set(score["priority_inputs"]) == {
        "class_utility", "rarity", "urgency", "feasibility", "evidence_quality",
    }
    assert score["priority_input_source"] == gt["priority_input_source"]
    assert score["known_but_anomalous"] is False  # single-pass chain (deferred-6)


def test_crossmatch_result(pipeline_result, ground_truth):
    """Step 6: CrossMatchResult present with the no_match_everywhere
    outcome."""
    xm = pipeline_result.bundle["crossmatch_result"]
    gt = ground_truth["expected"]["crossmatch"]
    assert xm["maximum_identity_tier"] == gt["maximum_identity_tier"]
    assert xm["known_object_probability"] <= gt["known_object_probability_max"]
    assert xm["coverage_utility"] == pytest.approx(gt["coverage_utility"])
    assert xm["required_queries_terminal"] is gt["required_queries_terminal"]
    assert xm["solar_system_screen"] == gt["solar_system_screen"]
    assert xm["evidence_state"] == gt["evidence_state"]
    assert len(xm["catalog_results"]) == 6


def test_triage_decision(pipeline_result, ground_truth):
    """Step 7: TriageDecision present with the expected scenario outcome
    (next_state, priority, queue_tier, exploration_flag, audit event)."""
    decision = pipeline_result.bundle["triage"]
    gt = ground_truth["expected"]["triage"]
    assert decision["next_state"] == gt["next_state"]
    assert decision["queue_tier"] == gt["queue_tier"]
    assert decision["priority"] == pytest.approx(gt["priority_approx"], abs=0.01)
    assert decision["exploration_flag"] is gt["exploration_flag"]
    assert decision["transition_reason"] == gt["transition_reason"]
    audit = decision["audit_event"]
    assert len(audit["event_hash"]) == 64
    assert len(audit) == 17  # 16 canonical fields + event_hash
    assert decision["gate_state"] == "ON"  # Phase 1 gate (config-driven)


def test_candidate_record_zod_valid(pipeline_result, require_zod):
    """Steps 8-9: the assembled record validates against the REAL web BFF
    zod schema (Node/tsx script exit 0 - AC3)."""
    assert pipeline_result.zod_passed is True
    assert pipeline_result.bundle["zod_validation"]["exit_code"] == 0
    assert pipeline_result.bundle["zod_validation"]["passed"] is True


def test_candidate_record_status_matches_triage(pipeline_result, ground_truth):
    rec = pipeline_result.candidate
    assert rec["status"] == ground_truth["expected"]["triage"]["next_state"]
    assert rec["scores"]["priority"] == pytest.approx(
        ground_truth["expected"]["triage"]["priority_approx"], abs=0.01
    )
    assert rec["extension"]["queue_tier"] == ground_truth["expected"]["triage"]["queue_tier"]
    assert rec["evidence"]["evidence_hash"] == pipeline_result.evidence_hash
    assert rec["evidence_state"] == "COMPLETE"
    assert rec["evidence_last_attempt_at"] == pipeline_result.run_clock_iso


def test_determinism_pinned_hashes(pipeline_result, ground_truth):
    """The feature_hash and evidence_hash are deterministic across runs
    (pinned from the first run; the fixed run_clock keeps every timestamp
    reproducible)."""
    gt = ground_truth["expected"]
    assert pipeline_result.feature_hash == gt["feature_hash"]
    assert pipeline_result.evidence_hash == gt["evidence_hash"]
    assert pipeline_result.candidate_id == gt["candidate_id"]
    assert pipeline_result.run_clock_iso == "2026-12-16T00:00:00Z"


def test_clean_path_documented_outcome(cfg, tmp_path):
    """AC4: clean.fits -> zero detections -> the documented outcome
    (exit-0-equivalent: empty candidate list, zod skipped, note emitted).
    """
    result = run_pipeline(cfg, science=cfg.clean_science, out_dir=tmp_path / "clean")
    assert result.empty is True
    assert result.detection_count == 0
    assert result.candidate is None
    assert result.zod_passed is None
    assert result.bundle["candidates"] == []
    assert "zero detections" in (result.note or "")
    assert result.out_paths["candidate"].is_file()
    assert result.out_paths["compatibility_report"].is_file()
    bundle = json.loads(result.out_paths["candidate"].read_text(encoding="utf-8"))
    assert bundle["detection_count"] == 0
    assert "zero detections" in bundle["note"]


def test_evidence_payload_fixture_uri_canonical_machine_invariant():
    """Regression (2026-12-17 CI determinism failure, run #6 on 144bbc3f):
    the wheel-installed crossmatch resolved its fixture-URI anchors against
    the venv location; on Linux (site-packages one directory deeper) both
    anchors missed and the ABSOLUTE checkout path leaked into
    query_manifest_uri, so the runner computed evidence_hash 449f7308...
    instead of the pinned fe4db48e.... canonical_fixture_uri must collapse
    every machine/checkout form of the same fixture to ONE string, and the
    built evidence payload must contain no backslash / drive letter /
    absolute path."""
    from integration.bridges.to_candidate import (
        build_evidence_payload,
        canonical_fixture_uri,
    )

    cid = "15eef39c-6556-5dcf-a0bb-14b035b5bb7c"
    tail = f"fixtures/catalogs/no_match/gaia_dr4_{cid}.json"
    canonical = f"astra-fixture://{tail}"
    forms = [
        canonical,  # repo-source / Windows-venv relative form
        f"astra-fixture://E:/AI PROJECT/NASA/services/integration/{tail}",
        "astra-fixture://C:\\Users\\dev\\NASA\\services\\integration\\"
        + tail.replace("/", "\\"),
        "astra-fixture:///home/runner/work/NASA-Anomaly-Detection/"
        "NASA-Anomaly-Detection/services/integration/" + tail,
    ]
    canon = {canonical_fixture_uri(f) for f in forms}
    assert canon == {canonical}, f"machine forms did not collapse to one: {canon}"
    # non-fixture URIs pass through untouched
    assert canonical_fixture_uri("memory://diffextract/r/features") == "memory://diffextract/r/features"

    class _Rec:
        detection_id = "d0b2e083-4ebf-5454-8336-8e34c2c114c6"

        def to_avro_dict(self):
            return {
                "features_uri": "memory://diffextract/r/features",
                "run_manifest_uri": "memory://diffextract/r/manifest",
            }

    class _Score:
        feature_hash = "fh"
        real_probability = 0.97
        anomaly_score = 0.85
        ood_score = 0.15

    class _XM:
        def to_dict(self):
            return {
                "catalog_results": [
                    {"catalog": "Gaia", "query_manifest_uri": forms[0]},
                    {"catalog": "NED", "query_manifest_uri": forms[3]},
                ]
            }

    payload = build_evidence_payload(
        record=_Rec(), score_result=_Score(), crossmatch_result=_XM()
    )
    blob = json.dumps(payload, default=str)
    assert "\\" not in blob, "backslash survived into the canonical payload"
    assert not re.search(r"\b[A-Z]:[\\/]", blob), "drive letter in canonical payload"
    assert "/home/" not in blob and "AI PROJECT" not in blob
    assert payload["crossmatch"]["catalog_results"][0]["query_manifest_uri"] == canonical
    assert payload["crossmatch"]["catalog_results"][1]["query_manifest_uri"] == canonical
