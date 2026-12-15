"""End-to-end engine tests over the four fixture scenarios, plus the
automated eligibility evaluator and the CLI entry point."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys

import pytest

from conftest import (
    AMBIGUOUS_ID,
    CANDIDATE_DIR,
    CONFIRMED_ID,
    CONFIG_PATH,
    MOVER_ID,
    NOMATCH_ID,
    ROOT,
    candidate_path,
)
from crossmatch.adapter_protocol import CoverageState, Hypothesis, Morphology
from crossmatch.dependency_groups import (
    DependencyGroup,
    aggregator_suppressed,
    combine_known_logit,
    group_log_likelihood_ratios,
)
from crossmatch.engine import (
    CandidateLoadError,
    crossmatch_candidate,
    evaluate_unidentified_eligibility,
    load_candidate,
    set_known_hypotheses,
)
from crossmatch.tiers import IdentityTier

ALL_KEYS = ("gaia_dr4", "twomass", "allwise", "ned", "simbad", "mpc")


def run(config, candidate_id):
    candidate = load_candidate(candidate_path(candidate_id))
    result = crossmatch_candidate(candidate, config)
    return candidate, result


# --------------------------------------------------------------- scenarios


def test_confirmed_scenario(config):
    candidate, result = run(config, CONFIRMED_ID)
    assert result.known_object_probability >= 0.995
    assert result.maximum_identity_tier is IdentityTier.CONFIRMED
    assert result.evidence_state.value == "COMPLETE"
    assert result.coverage_utility == pytest.approx(1.0)
    assert result.required_queries_terminal is True
    assert result.solar_system_screen == "SCREENED_CLEAR"

    by_key = {o.key: o for o in result.catalog_results}
    gaia = by_key["gaia_dr4"]
    assert gaia.coverage_state is CoverageState.MATCHED
    assert len(gaia.matches) == 1
    match = gaia.matches[0]
    assert match.hypothesis is Hypothesis.SAME_ASTROPHYSICAL_OBJECT
    assert match.propagation_method == "tangent_plane"
    # The fixture was designed so PM propagation to the candidate epoch lands
    # the match within ~0.03" of the candidate position.
    separation = math.hypot(*match.separation_arcsec)
    assert separation < 0.05
    assert gaia.identity_posterior >= 0.99
    # All other catalogs are terminal clears.
    for key in ALL_KEYS:
        if key == "gaia_dr4":
            continue
        assert by_key[key].coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE, key


def test_confirmed_eligibility_blocked_by_known_match(config):
    candidate, result = run(config, CONFIRMED_ID)
    eligibility = evaluate_unidentified_eligibility(candidate, result, config)
    assert eligibility["all_automated_conditions_met"] is False
    assert eligibility["conditions"]["cond1_no_known_probable_and_low_global_posterior"] is False
    assert eligibility["human_gate"].startswith("PENDING")


def test_nomatch_scenario(config):
    candidate, result = run(config, NOMATCH_ID)
    assert 0.02 < result.known_object_probability < 0.04  # pinned near prior 0.03
    assert result.maximum_identity_tier is IdentityTier.NO_MATCH
    assert result.evidence_state.value == "COMPLETE"
    assert result.coverage_utility == pytest.approx(1.0)
    assert result.required_queries_terminal is True
    assert result.solar_system_screen == "SCREENED_CLEAR"
    for outcome in result.catalog_results:
        assert outcome.coverage_state is CoverageState.NO_MATCH_WITHIN_COVERAGE
        assert outcome.identity_tier is IdentityTier.NO_MATCH


def test_nomatch_passes_automated_eligibility(config):
    candidate, result = run(config, NOMATCH_ID)
    eligibility = evaluate_unidentified_eligibility(candidate, result, config)
    assert eligibility["all_automated_conditions_met"] is True, eligibility["conditions"]
    assert eligibility["human_gate"].startswith("PENDING")


def test_ambiguous_scenario(config):
    candidate, result = run(config, AMBIGUOUS_ID)
    assert 0.10 <= result.known_object_probability < 0.90
    assert result.maximum_identity_tier is IdentityTier.AMBIGUOUS
    gaia = next(o for o in result.catalog_results if o.key == "gaia_dr4")
    assert gaia.identity_tier is IdentityTier.AMBIGUOUS
    assert gaia.matches[0].propagation_method == "tangent_plane"


def test_ambiguous_eligibility_blocked_by_posterior(config):
    candidate, result = run(config, AMBIGUOUS_ID)
    eligibility = evaluate_unidentified_eligibility(candidate, result, config)
    # Global P(K) >= 0.10 fails the low-known requirement of condition 1.
    assert eligibility["conditions"]["cond1_no_known_probable_and_low_global_posterior"] is False
    assert eligibility["all_automated_conditions_met"] is False


def test_mover_scenario(config):
    candidate, result = run(config, MOVER_ID)
    assert result.solar_system_screen == "POSSIBLE_MOVING_OBJECT"
    mpc = next(o for o in result.catalog_results if o.key == "mpc")
    assert mpc.coverage_state is CoverageState.MATCHED
    assert mpc.matches[0].hypothesis is Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT
    assert mpc.matches[0].propagation_method == "as_is"  # ephemeris, no PM
    # The SSO match blocks automated eligibility even though the global
    # posterior stays low (the ephemeris match is far from the candidate).
    eligibility = evaluate_unidentified_eligibility(candidate, result, config)
    assert eligibility["conditions"]["cond5_sso_screen_clear"] is False
    assert eligibility["all_automated_conditions_met"] is False
    # Condition 4 also fails: P(real) 0.94 < 0.95 and combined S/N 9.0 < 10.
    assert eligibility["conditions"]["cond4_real_and_snr_requirements"] is False


def test_candidate_record_shape():
    candidate = load_candidate(candidate_path(CONFIRMED_ID))
    assert candidate.candidate_id == CONFIRMED_ID
    assert candidate.position.ra_deg == pytest.approx(150.113245)
    assert candidate.real_probability == pytest.approx(0.982)
    assert candidate.independent_exposures == 2
    assert candidate.combined_snr == pytest.approx(10.42)
    assert candidate.quality_flags == ()
    assert candidate.filters == ("F158", "F184")


def test_load_candidate_rejects_bad_schema(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"candidate_id": "x"}), encoding="utf-8")
    with pytest.raises(CandidateLoadError, match="schema_version"):
        load_candidate(bad)


def test_load_candidate_lists_all_missing_fields(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"schema_version": "astra.candidate.v1", "candidate_id": "x", "position": {}}),
        encoding="utf-8",
    )
    with pytest.raises(CandidateLoadError) as excinfo:
        load_candidate(bad)
    message = str(excinfo.value)
    for field in ("ra_icrs_deg", "dec_icrs_deg", "covariance_arcsec2", "epoch_mjd_tdb"):
        assert field in message
    assert "detection_summary.independent_exposures" in message


# ------------------------------------------------------------- output shape


def test_result_dict_shape(config):
    _, result = run(config, NOMATCH_ID)
    payload = result.to_dict()
    for key in (
        "candidate_id",
        "maximum_identity_tier",
        "known_object_probability",
        "coverage_utility",
        "required_queries_terminal",
        "solar_system_screen",
        "evidence_state",
        "algorithm_version",
        "catalog_results",
    ):
        assert key in payload, key
    assert len(payload["catalog_results"]) == 6
    for entry in payload["catalog_results"]:
        for key in (
            "catalog",
            "release",
            "status",
            "search_radius_arcsec",
            "query_manifest_uri",
            "response_sha256",
            "identity_tier",
            "posterior",
            "hypothesis",
            "matches",
        ):
            assert key in entry, key
        assert entry["hypothesis"] is None  # no matches at all


# ---------------------------------------------------- dependency-group math


def test_aggregator_suppression_rule():
    aggregators = {"ned", "simbad"}
    # NED matched while a required non-aggregator (Gaia) also matched: suppress.
    assert aggregator_suppressed("ned", {"ned", "gaia_dr4"}, aggregators) is True
    # NED matched alone: its evidence stands.
    assert aggregator_suppressed("ned", {"ned"}, aggregators) is False
    # Gaia is not an aggregator: never suppressed.
    assert aggregator_suppressed("gaia_dr4", {"gaia_dr4", "ned"}, aggregators) is False
    # Unmatched catalogs are never suppressed.
    assert aggregator_suppressed("twomass", {"gaia_dr4"}, aggregators) is False


def test_group_log_lrs_max_combination_and_singletons():
    groups = {"ir_pair": DependencyGroup(name="ir_pair", members=("twomass", "allwise"), weight=0.6)}
    lrs = {
        "gaia_dr4": math.log(100.0),
        "twomass": 0.0,
        "allwise": math.log(50.0),
        "ned": 0.0,
        "simbad": 0.0,
        "mpc": 0.0,
    }
    out = group_log_likelihood_ratios(lrs, groups, set())
    assert out["ir_pair"] == pytest.approx(math.log(50.0))  # conservative max
    assert out["single:gaia_dr4"] == pytest.approx(math.log(100.0))
    assert out["single:ned"] == 0.0


def test_group_log_lrs_suppressed_members_excluded():
    groups = {"ir_pair": DependencyGroup(name="ir_pair", members=("twomass", "allwise"), weight=0.6)}
    lrs = {"twomass": math.log(80.0), "allwise": math.log(50.0)}
    out = group_log_likelihood_ratios(lrs, groups, {"twomass"})
    assert out["ir_pair"] == pytest.approx(math.log(50.0))


def test_combine_known_logit_weights():
    prior_known = 0.03
    logit = combine_known_logit(
        prior_known,
        {"single:gaia_dr4": math.log(100.0), "ir_pair": math.log(50.0)},
        {"ir_pair": 0.6},
    )
    expected = math.log(prior_known / (1.0 - prior_known)) + math.log(100.0) + 0.6 * math.log(50.0)
    assert logit == pytest.approx(expected, rel=1e-12)


# ---------------------------------------------------------------------- CLI


def test_cli_end_to_end(tmp_path):
    out_path = tmp_path / "result.json"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "crossmatch",
            "--config",
            str(CONFIG_PATH),
            "--candidate",
            str(candidate_path(CONFIRMED_ID)),
            "--output",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        env=env,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["candidate_id"] == CONFIRMED_ID
    assert payload["maximum_identity_tier"] == "CONFIRMED"
    assert payload["known_object_probability"] >= 0.995
    assert payload["evidence_state"] == "COMPLETE"
    # In-process and CLI runs must agree; the CLI rounds probabilities to
    # 6 decimals for the output file, so compare at that precision.
    _, result = run(_session_config(), CONFIRMED_ID)
    assert payload["known_object_probability"] == pytest.approx(
        result.known_object_probability, abs=1e-6
    )
    assert payload["maximum_identity_tier"] == result.maximum_identity_tier.value


def _session_config():
    from crossmatch.config import CrossmatchConfig

    return CrossmatchConfig.load(CONFIG_PATH)


def test_cli_missing_candidate_exits_2(tmp_path):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "crossmatch",
            "--config",
            str(CONFIG_PATH),
            "--candidate",
            str(tmp_path / "nope.json"),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        env=env,
        timeout=120,
    )
    assert proc.returncode == 2
    assert "error" in proc.stderr