"""Bridge tests (task R5): every bridge maps the documented fields;
round-trip determinism; feature_hash is computed via anomaly's own
function (called, never re-implemented).

Synthetic DetectionRecords exercise the pure bridge functions (no FITS,
fast); the to_triage / to_candidate artifact tests consume the shared
session pipeline run (real module objects behind the emitted JSON).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
import yaml

from anomaly.config import AnomalyConfig
from anomaly.engine import AnomalyEngine
from anomaly.feature_hash import compute_feature_hash
from crossmatch.engine import load_candidate as load_crossmatch_candidate
from diffextract.models import (
    DetectionRecord,
    PhotometryBlock,
    PositionCovariance,
    ShapeBlock,
)
from triage.models import load_candidate as load_triage_candidate
from triage.models import load_crossmatch as load_triage_crossmatch

from integration.bridges import anomaly_models, diff_to_anomaly, to_crossmatch
from integration.bridges.diff_to_anomaly import BridgeError
from integration.pipeline import _load_anomaly_config

DETECTION_ID = "test-detection-0001"
PRIORITY_INPUT_FIELDS = {"class_utility", "rarity", "urgency", "feasibility", "evidence_quality"}


def make_record(
    detection_id: str = DETECTION_ID,
    *,
    measurement_status: str = "MEASURED",
    flux: float | None = 5000.0,
    snr: float | None = 42.0,
) -> DetectionRecord:
    """A synthetic but fully-shaped MEASURED DetectionRecord (exact
    diffextract dataclass fields - discovered by reading models.py)."""
    return DetectionRecord(
        detection_id=detection_id,
        event_id="test-event-0001",
        object_id=None,
        source_product_id="roman-sim-wfi-f158-v0",
        native_detection_id="native-0001",
        ra_icrs_deg=150.1234,
        dec_icrs_deg=2.0871,
        healpix_nside64=23787,
        epoch_mjd_tdb=61010.0,
        position_covariance=PositionCovariance(
            cov_alpha_star_arcsec2=0.001,
            cov_alpha_delta_arcsec2=0.0002,
            cov_delta_arcsec2=0.0012,
            systematic_floor_arcsec=0.005,
        ),
        photometry=PhotometryBlock(
            method="KRON",
            filter_id="F158",
            flux_njy=flux,
            flux_error_njy=120.0,
            mag_ab=22.5,
            mag_error_ab=0.03,
            snr=snr,
            is_upper_limit=False,
            limiting_flux_njy_5sigma=1500.0,
            measurement_status=measurement_status,
        ),
        shape=ShapeBlock(
            a_arcsec=0.11,
            b_arcsec=0.09,
            theta_deg=55.0,
            kron_radius_arcsec=0.16,
            r90_arcsec=0.30,
            trail_length_arcsec=None,
        ),
        quality_flags=(),
        features_uri="memory://astra-evidence/test/features.json",
        run_manifest_uri="memory://astra-evidence/test/run.json",
        input_sha256="0" * 64,
        extension={
            "survey": "ROMAN-SIM",
            "source_id": "test",
            "observation_date": 20423,
            "bandpass_version": "roman-sim-1",
            "ingested_at_ms": None,
        },
    )


# ---------------------------------------------------------------------------
# diffextract -> anomaly
# ---------------------------------------------------------------------------


def test_feature_groups_and_bounds(cfg):
    """The feature vector carries every required group and every bounded
    leaf within the anomaly config's declared bounds (the engine's
    abstention checks pass on a well-formed record)."""
    record = make_record()
    curve = diff_to_anomaly.synthesize_lightcurve(record.detection_id, cfg.lightcurve_template)
    features = diff_to_anomaly.build_features(record, curve)
    for group in ("cutout", "photometry", "lightcurve"):
        assert group in features
        assert isinstance(features[group], dict) and features[group]
    anomaly_cfg = _load_anomaly_config(cfg)
    for name, (lo, hi) in anomaly_cfg.feature_bounds.items():
        assert name in features, f"bounded feature {name!r} missing from the vector"
        value = features[name]
        assert isinstance(value, (int, float)), f"{name} is not numeric"
        assert lo <= value <= hi, f"{name}={value} outside [{lo}, {hi}]"


def test_features_deterministic(cfg):
    record = make_record()
    curve = diff_to_anomaly.synthesize_lightcurve(record.detection_id, cfg.lightcurve_template)
    assert diff_to_anomaly.build_features(record, curve) == diff_to_anomaly.build_features(record, curve)


def test_lightcurve_seeded_by_detection_id(cfg):
    c1 = diff_to_anomaly.synthesize_lightcurve(DETECTION_ID, cfg.lightcurve_template)
    c2 = diff_to_anomaly.synthesize_lightcurve(DETECTION_ID, cfg.lightcurve_template)
    c3 = diff_to_anomaly.synthesize_lightcurve("other-detection", cfg.lightcurve_template)
    assert c1 == c2, "same detection_id must produce the same curve"
    assert c1 != c3, "different detection_id must produce a different curve"
    assert len(c1) == 48
    summary = diff_to_anomaly.lightcurve_summary(c1)
    assert summary["n_points"] == 48.0
    assert set(summary) == {
        "n_points", "time_span_mjd", "flux_median_njy", "flux_amplitude_njy", "flux_err_median_njy",
    }


def test_feature_hash_uses_anomaly_own_function(cfg):
    """The bridge hash equals a direct call to anomaly's
    compute_feature_hash with the same inputs (task R2 step 2: call it,
    do not re-implement)."""
    record = make_record()
    curve = diff_to_anomaly.synthesize_lightcurve(record.detection_id, cfg.lightcurve_template)
    features = diff_to_anomaly.build_features(record, curve)
    anomaly_cfg = _load_anomaly_config(cfg)
    bridge_hash = diff_to_anomaly.compute_bridge_feature_hash(record, features, anomaly_cfg)
    direct = compute_feature_hash(
        detection_id=record.detection_id,
        features=features,
        model_versions=anomaly_cfg.model_versions.to_dict(),
        schema_version=anomaly_cfg.schema_version,
        numeric_rule_version=anomaly_cfg.numeric_rule_version,
    )
    assert bridge_hash == direct
    assert len(bridge_hash) == 64


def test_detection_input_contract(cfg):
    record = make_record()
    di = diff_to_anomaly.build_detection_input(record, cfg.lightcurve_template)
    assert di.detection_id == record.detection_id
    # Single-pass chain: crossmatch runs after anomaly; no density
    # producer; priority inputs resolve from the anomaly config.
    assert di.crossmatch_result is None
    assert di.local_density is None
    assert di.priority_inputs is None
    assert "cutout" in di.features and "photometry" in di.features and "lightcurve" in di.features


def test_bridge_rejects_non_measured(cfg):
    record = make_record(measurement_status="NON_DETECTION", flux=None, snr=None)
    with pytest.raises(BridgeError):
        diff_to_anomaly.build_detection_input(record, cfg.lightcurve_template)


def test_model_fixtures_score_without_abstaining(cfg, tmp_path):
    """The injected model fixtures (hash-keyed, pinned versions) let the
    REAL anomaly engine score the bridged input without abstaining, and
    the reported model versions match the config pins."""
    record = make_record()
    di = diff_to_anomaly.build_detection_input(record, cfg.lightcurve_template)
    raw = yaml.safe_load(Path(cfg.anomaly_config).read_text(encoding="utf-8"))
    models_dir = tmp_path / "models"
    raw["fixtures"] = {
        "models_dir": str(models_dir),
        "calibration_path": str(cfg.anomaly_calibration_path),
        "embeddings_path": str(tmp_path / "embeddings.json"),
    }
    anomaly_cfg = AnomalyConfig.from_dict(raw, base_dir=Path(cfg.anomaly_config).parent)
    feature_hash = diff_to_anomaly.compute_bridge_feature_hash(record, di.features, anomaly_cfg)
    written = anomaly_models.write_model_fixtures(
        models_dir, feature_hash, anomaly_cfg.model_versions.to_dict()
    )
    assert len(written) == 3
    anomaly_models.write_embeddings(
        tmp_path / "embeddings.json", feature_hash, di.features, record.detection_id
    )
    result = AnomalyEngine(anomaly_cfg).score(di)
    assert not result.abstained
    assert result.real_probability == pytest.approx(0.97)
    assert result.anomaly_score == pytest.approx(0.85)
    assert result.ood_score == pytest.approx(0.15)
    assert result.model_versions is not None
    assert result.model_versions.real_bogus == anomaly_cfg.model_versions.real_bogus
    assert result.model_versions.anomaly == anomaly_cfg.model_versions.anomaly
    assert result.model_versions.ood == anomaly_cfg.model_versions.ood
    assert result.neighbors, "embedding decoys must make the neighbor search non-empty"
    assert result.priority_input_source == "config"


# ---------------------------------------------------------------------------
# to_crossmatch
# ---------------------------------------------------------------------------


def test_candidate_id_deterministic():
    cid1 = to_crossmatch.candidate_id_for(DETECTION_ID)
    cid2 = to_crossmatch.candidate_id_for(DETECTION_ID)
    cid3 = to_crossmatch.candidate_id_for("other-detection")
    assert cid1 == cid2
    assert cid1 != cid3
    uuid.UUID(cid1)  # parses as a uuid (parent 5.3 wants uuid ids)


def test_crossmatch_candidate_loads_via_sibling_loader(cfg, tmp_path):
    """The bridged record passes crossmatch's OWN loader validation."""
    record = make_record()
    rec = to_crossmatch.build_crossmatch_candidate_record(record, None)
    path = to_crossmatch.write_candidate_json(tmp_path / "xm_candidate.json", rec)
    loaded = load_crossmatch_candidate(path)
    assert loaded.candidate_id == rec["candidate_id"]
    assert rec["schema_version"] == "astra.candidate.v1"
    assert rec["detection_summary"]["independent_exposures"] == 1
    assert rec["detection_summary"]["survey"] == "ROMAN-SIM"
    # covariance triple in crossmatch's documented [var_ra, cov, var_dec] order
    assert len(rec["position"]["covariance_arcsec2"]) == 3


def test_catalog_fixtures_materialize_and_ensure(tmp_path, ground_truth):
    cid = to_crossmatch.candidate_id_for(DETECTION_ID)
    written = to_crossmatch.materialize_catalog_fixtures(
        cid, tmp_path / "cats", retrieved_at="2026-12-16T00:00:00Z"
    )
    assert len(written) == 6
    assert to_crossmatch.ensure_catalog_fixtures(cid, tmp_path / "cats") == []
    assert sorted(to_crossmatch.ensure_catalog_fixtures("other-cid", tmp_path / "cats")) == sorted(
        to_crossmatch.CATALOG_RELEASES
    )


def test_committed_catalog_fixtures_match_pipeline_id(cfg, ground_truth):
    """The committed fixture set matches the deterministic pipeline
    candidate id (no runtime materialization needed for the example
    config)."""
    cid = ground_truth["expected"]["candidate_id"]
    assert to_crossmatch.ensure_catalog_fixtures(cid, cfg.catalog_dir) == []


# ---------------------------------------------------------------------------
# to_triage / to_candidate (artifacts of the shared session run)
# ---------------------------------------------------------------------------


def test_triage_input_artifacts_load(pipeline_result, ground_truth):
    """The triage inputs the pipeline wrote via the bridges load through
    triage's OWN loaders and carry the documented values."""
    cand_path = pipeline_result.out_paths["triage_candidate"]
    xm_path = pipeline_result.out_paths["triage_crossmatch"]
    load_triage_candidate(cand_path)  # raises on any contract violation
    load_triage_crossmatch(xm_path)
    cand_raw = json.loads(cand_path.read_text(encoding="utf-8"))
    xm_raw = json.loads(xm_path.read_text(encoding="utf-8"))
    cid = ground_truth["expected"]["candidate_id"]
    assert cand_raw["candidate_id"] == cid
    assert cand_raw["status"] == "ENRICHING"
    assert set(cand_raw["priority_inputs"]) == PRIORITY_INPUT_FIELDS
    assert cand_raw["scores"]["real_probability"] == pytest.approx(0.97)
    assert cand_raw["scores"]["anomaly_score"] == pytest.approx(0.85)
    # crossmatch consumed verbatim (no transformation):
    assert xm_raw["maximum_identity_tier"] == "NO_MATCH"
    assert xm_raw["evidence_state"] == "COMPLETE"
    assert len(xm_raw["catalog_results"]) == 6


def test_candidate_record_has_all_blocks(pipeline_result, ground_truth):
    rec = pipeline_result.candidate
    assert rec is not None
    section_45 = (
        "schema_version", "candidate_id", "object_id", "assertion_version",
        "internal_designation", "status", "position", "detection_summary",
        "crossmatch", "scores", "provisional_classification", "evidence",
        "provenance", "review", "created_at", "updated_at",
    )
    phase1_42 = (
        "evidence_state", "evidence_retry_count", "evidence_last_attempt_at",
        "evidence_stale_reason",
    )
    for field in section_45 + phase1_42 + ("extension",):
        assert field in rec, f"missing section 4.5 / 4.2 field {field!r}"
    assert rec["schema_version"] == "astra.candidate.v1"
    assert rec["candidate_id"] == ground_truth["expected"]["candidate_id"]
    assert rec["status"] == ground_truth["expected"]["triage"]["next_state"]
    # gap-13 resolution: null-valued optional catalog keys were dropped.
    for row in rec["crossmatch"]["catalog_results"]:
        assert "hypothesis" not in row or row["hypothesis"] is not None
    # provenance carries real module values where they exist:
    assert rec["provenance"]["run_id"]
    assert rec["provenance"]["model_versions"]["real_bogus"]
    assert rec["provenance"]["policy_version"] == "triage-policy-v0.1.0"
    # extension carries the exact module field names:
    ext = rec["extension"]
    for key in ("queue_tier", "priority_inputs", "config_hash", "feature_hash",
                "known_but_anomalous", "crowded_field_ambiguity",
                "anomaly_conformal_set", "priority_input_source", "model_versions",
                "crossmatch_algorithm_version", "exploration_flag",
                "triage_transition_reason", "module_config_hashes"):
        assert key in ext, f"extension missing {key!r}"
    assert set(ext["priority_inputs"]) == PRIORITY_INPUT_FIELDS
    # The four science-module config hashes (the integration wiring hash
    # is extension.config_hash itself; the bundle carries all five).
    assert set(ext["module_config_hashes"]) == {"diffextract", "anomaly", "crossmatch", "triage"}
    assert set(pipeline_result.bundle["config_hashes"]) == {
        "diffextract", "anomaly", "crossmatch", "triage", "integration",
    }
