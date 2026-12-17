"""End-to-end pipeline tests (R7/R8, AC4-AC10).

The four committed fixtures must produce the four scientifically correct
dispositions through the FULL chain (two-pass preprocessing -> BLS -> TLS ->
vetting -> classifier -> registry -> emit):

  transit_injected   -> PLANET_CANDIDATE   (recovery within documented
  flat_baseline      -> UNKNOWN              tolerances; deterministic
  stellar_variability -> STELLAR_VARIABILITY candidate_id + evidence_hash)
  eclipsing_binary   -> ECLIPSING_BINARY   (also an exact TESS-EB registry
                                            match -> posterior 0.999)

Plus: the §4.8 schema anchor (structure equality), missing-centroid
containment (never a silent pass), and the replay bundle written to
output_dir.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import numpy as np
import pytest

from conftest import TARGET_POSITION
from exoplanet.models import (
    DISPOSITION_ECLIPSING_BINARY,
    DISPOSITION_INCOMPLETE_EVIDENCE,
    DISPOSITION_PLANET_CANDIDATE,
    DISPOSITION_STELLAR_VARIABILITY,
    DISPOSITION_UNKNOWN,
    SCHEMA_VERSION,
    STATUS_PENDING_REVIEW,
    VALID_DISPOSITIONS,
)
from exoplanet.pipeline import run_pipeline

ANCHOR_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "candidates" / "transit_candidate.json"
)


@pytest.fixture(scope="session")
def canonical_candidate(config, transit_lc, transit_centroid, registry_fixtures):
    """The canonical e2e run mirrored by the committed schema anchor."""
    return run_pipeline(
        transit_lc, config,
        registry_fixtures=registry_fixtures,
        centroid_series=transit_centroid,
        target_position=TARGET_POSITION,
    )


def _key_shape(obj):
    if isinstance(obj, dict):
        return {k: _key_shape(v) for k, v in sorted(obj.items())}
    if isinstance(obj, list):
        return [_key_shape(obj[0])] if obj else []
    return type(obj).__name__


# ------------------------------------------------------------- happy path
def test_transit_injected_is_planet_candidate(config, canonical_candidate,
                                              transit_ground_truth):
    c = canonical_candidate
    d = c.to_dict()
    v, s = d["vetting"], d["search"]
    assert v["disposition"] == DISPOSITION_PLANET_CANDIDATE
    assert v["planet_candidate_probability"] >= config.classifier.p_planet_candidate_threshold
    assert v["hard_gates_passed"] is True
    gt = transit_ground_truth
    # documented recovery tolerances (test_bls pins the same numbers)
    assert abs(s["period_days"] - gt["period_days"]) / gt["period_days"] <= 0.0015
    assert abs(s["epoch_bjd_tdb"] - gt["epoch_bjd_tdb"]) * 24.0 * 60.0 <= 10.0
    assert abs(s["duration_hours"] - gt["duration_hours"]) / gt["duration_hours"] <= 0.15
    assert abs(s["depth_ppm"] - gt["depth_ppm"]) / gt["depth_ppm"] <= 0.30
    assert s["transit_count"] == gt["n_transits"]
    # TLS corroboration reported on the candidate
    assert s["tls_sde"] is not None and s["tls_sde"] >= config.tls.sde_min
    # centroid evidence present (series was supplied)
    assert v["centroid_shift_significance"] is not None
    assert v["centroid_method"] == "moments_in_out_and_difference_image"


def test_candidate_identity_and_schema(config, canonical_candidate):
    c = canonical_candidate
    d = c.to_dict()
    assert d["schema_version"] == SCHEMA_VERSION == "astra.transit-candidate.v1"
    assert d["status"] == STATUS_PENDING_REVIEW
    assert d["assertion_version"] == 1
    parsed = uuid.UUID(d["candidate_id"])  # raises if malformed
    assert parsed.version == 5  # UUIDv5 derivation (§4.1)
    assert re.fullmatch(r"[0-9a-f]{64}", d["evidence_hash"])
    # target block reflects the fixture + supplied position
    t = d["target"]
    assert t["target_id"] and t["mission"] == "TESS"
    assert t["ra_icrs_deg"] == TARGET_POSITION["ra_icrs_deg"]
    assert t["dec_icrs_deg"] == TARGET_POSITION["dec_icrs_deg"]
    # registry: the fixture set has no match for this target -> novel candidate
    r = d["registry"]
    assert r["confirmed_planet_match_posterior"] == 0.0
    assert r["tess_eb_match_posterior"] == 0.0
    assert r["toi_koi_match"] is None
    # every disposition the pipeline can emit is a §4.8-valid label
    assert v_disposition_valid(d)


def v_disposition_valid(d):
    return d["vetting"]["disposition"] in VALID_DISPOSITIONS


def test_pipeline_is_deterministic(config, transit_lc, transit_centroid,
                                   registry_fixtures, canonical_candidate):
    again = run_pipeline(
        transit_lc, config,
        registry_fixtures=registry_fixtures,
        centroid_series=transit_centroid,
        target_position=TARGET_POSITION,
    )
    assert again.candidate_id == canonical_candidate.candidate_id
    assert again.evidence_hash == canonical_candidate.evidence_hash
    assert again.to_dict() == canonical_candidate.to_dict()


# ------------------------------------------------------------ schema anchor
def test_schema_anchor_structure_matches_emitted_candidate(canonical_candidate):
    assert ANCHOR_PATH.is_file(), "missing committed schema anchor"
    anchor = json.loads(ANCHOR_PATH.read_text(encoding="utf-8"))
    live = canonical_candidate.to_dict()
    assert _key_shape(live) == _key_shape(anchor), (
        "TransitCandidate structure drifted from the §4.8 schema anchor"
    )
    assert anchor["schema_version"] == SCHEMA_VERSION
    assert anchor["status"] == STATUS_PENDING_REVIEW


# ------------------------------------------------------ the other three fixtures
def test_flat_baseline_is_unknown(config, load_fixture_lc, registry_fixtures):
    c = run_pipeline(load_fixture_lc("flat_baseline"), config,
                     registry_fixtures=registry_fixtures)
    d = c.to_dict()
    assert d["vetting"]["disposition"] == DISPOSITION_UNKNOWN
    assert d["vetting"]["planet_candidate_probability"] == 0.0
    assert d["vetting"]["hard_gates_passed"] is False


def test_stellar_variability_is_variability(config, load_fixture_lc, registry_fixtures):
    c = run_pipeline(load_fixture_lc("stellar_variability"), config,
                     registry_fixtures=registry_fixtures)
    d = c.to_dict()
    assert d["vetting"]["disposition"] == DISPOSITION_STELLAR_VARIABILITY
    assert d["vetting"]["planet_candidate_probability"] < (
        config.classifier.p_planet_candidate_threshold
    )


def test_eclipsing_binary_is_rejected_and_registry_matched(config, load_fixture_lc,
                                                           registry_fixtures):
    c = run_pipeline(load_fixture_lc("eclipsing_binary"), config,
                     registry_fixtures=registry_fixtures)
    d = c.to_dict()
    v, s, r = d["vetting"], d["search"], d["registry"]
    assert v["disposition"] == DISPOSITION_ECLIPSING_BINARY
    # the secondary eclipse drove the rejection (§3.8 item 4: > 5 rejects)
    assert v["secondary_eclipse_significance"] is not None
    assert v["secondary_eclipse_significance"] > config.vetting.secondary_eclipse_reject
    # BLS recovered the PRIMARY eclipse (two-pass preprocessing regression)
    assert abs(s["period_days"] - 4.0) / 4.0 <= 0.02
    assert s["depth_ppm"] > 15000.0
    # exact match against the fixture TESS-EB entry -> confirmed identity
    assert r["tess_eb_match_posterior"] >= config.registry.tier_confirmed


def test_missing_centroid_is_never_a_planet_candidate(config, transit_lc,
                                                      registry_fixtures):
    """§3.8 failure containment: without centroid evidence the candidate
    cannot auto-escalate, even when every other statistic is clean."""
    c = run_pipeline(transit_lc, config, registry_fixtures=registry_fixtures,
                     centroid_series=None, target_position=TARGET_POSITION)
    d = c.to_dict()
    assert d["vetting"]["disposition"] != DISPOSITION_PLANET_CANDIDATE
    assert d["vetting"]["disposition"] == DISPOSITION_INCOMPLETE_EVIDENCE
    assert d["vetting"]["hard_gates_passed"] is False


# --------------------------------------------------------------- replay bundle
def test_output_dir_writes_replay_bundle(config, transit_lc, tmp_path):
    c = run_pipeline(transit_lc, config, output_dir=tmp_path)
    d = c.to_dict()
    replay_path = Path(d["replay_manifest_uri"])
    assert replay_path.parent == tmp_path
    assert replay_path.is_file()
    manifest = json.loads(replay_path.read_text(encoding="utf-8"))
    assert manifest["candidate_id"] == d["candidate_id"]
    assert manifest["evidence_hash"] == d["evidence_hash"]
    assert "preprocessing_replay" in manifest
    assert manifest["preprocessing_replay"]["n_input_points"] > 0
    assert "bls" in manifest and manifest["bls"]["passed_gates"] is True
    periodogram = tmp_path / f"{d['candidate_id']}.periodogram.csv"
    assert periodogram.is_file()
    first = periodogram.read_text(encoding="utf-8").splitlines()[0]
    assert first == "period_days,power"