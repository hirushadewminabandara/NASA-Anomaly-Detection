"""Report-build tests (R1/R3/AC3): §4.6 verbatim, strict anchor match,
deterministic identity, source field map, provisional derivations."""

from __future__ import annotations

import uuid

import pytest

from reporting.adapters.fixture_candidates import transit_with_toi_koi
from reporting.build_report import (
    BuildError,
    bjd_to_mjd_tdb,
    build_report,
    derive_report_id,
    detect_source,
    eigen_ellipse,
    finalize_package,
)
from reporting.canonical import canonical_json
from reporting.models import ReportStatus

ANCHOR_REPORT_ID = "1e612cb5-7406-58ad-957c-9887cbf1320a"


def test_strict_anchor_match(config, transient_candidate, report_anchor):
    """R1: canonical-bytes equality against the committed §4.6 anchor -
    strict key + type + value (canonical form distinguishes 3 from 3.0)."""
    report = build_report(transient_candidate, config)
    assert canonical_json(report.to_dict()) == canonical_json(report_anchor)


def test_anchor_is_draft_shape(report):
    assert report.status is ReportStatus.DRAFT
    assert report.package_sha256 is None
    assert report.schema_version == "astra.discovery-report.v1"
    assert report.sign_off.to_dict() == {
        "reviewer": None, "reviewer_signed_evidence_hash": None,
        "pi_approver": None, "pi_signed_package_sha256": None,
    }
    assert report.registry_submission.state == "NOT_SUBMITTED"
    assert report.exports.to_dict() == {"json_uri": None, "voevent_uri": None,
                                        "pdf_uri": None}


def test_report_id_deterministic(config, transient_candidate):
    r1 = build_report(transient_candidate, config)
    r2 = build_report(transient_candidate, config)
    assert r1.report_id == r2.report_id == ANCHOR_REPORT_ID
    # UUIDv5 over the §4.1 pattern.
    expected = uuid.uuid5(uuid.NAMESPACE_OID,
                          f"astra-reporting:report:v1:{transient_candidate['candidate_id']}:v3")
    assert r1.report_id == str(expected)


def test_detect_source():
    assert detect_source({"schema_version": "astra.candidate.v1"}) == "transient"
    assert detect_source({"schema_version": "astra.transit-candidate.v1"}) == "transit"
    with pytest.raises(BuildError, match="unsupported candidate schema_version"):
        detect_source({"schema_version": "astra.other.v1"})


def test_transient_field_map(config, transient_candidate, report):
    assert report.candidate_id == "019b20b2-7356-7f4c-9bd3-35c1d10c812f"
    assert report.assertion_version == 3
    assert report.evidence_hash == (
        "a7b98a8590a6f80f38a20f7c5321f4237c4d2a472d0a05ec98b87b826e95e183"
    )
    assert report.identifiers.internal_designation == "ASTRA-2026-000001"
    assert report.identifiers.report_correlation_id == "astra-2026-000001-v3"
    assert report.identifiers.registry_object_id is None
    assert report.identifiers.official_designation is None
    assert report.report_type == "DISCOVERY_CANDIDATE"
    assert report.discovery.first_detection_mjd_tdb == 61021.375
    assert report.discovery.observatory == "Roman simulated validation product"
    assert report.discovery.instrument == "WFI"
    assert report.discovery.observer_program == "ASTRA science validation"
    assert report.discovery.discovery_or_rediscovery == "UNRESOLVED_PENDING_REGISTRY_CHECK"
    assert report.position.frame == "ICRS"
    assert report.position.ra_deg == 150.113245
    assert report.position.dec_deg == 2.214831
    assert report.machine_analysis.real_probability == 0.982
    assert report.machine_analysis.anomaly_score == 0.91
    assert report.machine_analysis.provisional_class == "UNKNOWN"
    mv = report.machine_analysis.model_versions.to_dict()
    assert mv == {"real_bogus": "rb-convnext-12", "anomaly": "anomaly-stack-8",
                  "classifier": "lc-transformer-17"}
    assert "ood" not in mv  # §4.6 shows the 3-key shape; ood omitted (documented)
    assert report.provenance.replay_manifest_uri == (
        "s3://astra-replay/candidates/019b20b2/v3.json"
    )
    assert report.provenance.audit_root is None  # null placeholder (TODO.md)
    assert report.photometry == []  # §4.5 carries no photometry rows (D2)
    assert report.spectra == []


def test_catalog_row_mapping(report):
    rows = [r.to_dict() for r in report.catalog_crossmatches]
    gaia, ned = rows
    # Gaia: identity_result from `status` (no identity_tier on the row).
    assert gaia == {
        "catalog": "Gaia", "release": "DR4",
        "identity_result": "NO_MATCH_WITHIN_COVERAGE",
        "query_manifest_uri": "s3://astra-evidence/xmatch/019b20b2/gaia-dr4.json",
    }
    # NED: identity_result from `identity_tier` (NO_MATCH), hypothesis carried,
    # object_name omitted when absent (§4.6 example carries it; the fixture
    # row does not - omit, never zero-fill).
    assert ned == {
        "catalog": "NED", "release": "2026-12-13-snapshot",
        "identity_result": "NO_MATCH", "hypothesis": "HOST_OR_RELATED_OBJECT",
    }


def test_eigen_ellipse_derivation():
    ell = eigen_ellipse([0.0025, 0.0002, 0.0021])
    assert ell.major == 0.0508216756166
    assert ell.minor == 0.0449127742132
    assert ell.position_angle_deg == 22.5  # atan(sqrt(2)-1) exactly
    # Degenerate: isotropic covariance -> PA 0 (var_ra >= var_dec branch).
    ell2 = eigen_ellipse([0.01, 0.0, 0.01])
    assert ell2.major == ell2.minor == 0.1
    # var_ra < var_dec -> major axis along dec -> PA 90.
    ell3 = eigen_ellipse([0.0001, 0.0, 0.0004])
    assert ell3.position_angle_deg == 90.0
    with pytest.raises(BuildError):
        eigen_ellipse([0.0025, 0.0002])  # wrong length


def test_bjd_to_mjd():
    # 2459000.1467671134 - 2400000.5 = 58999.6467671134 -> 12 sig digits.
    assert bjd_to_mjd_tdb(2459000.1467671134) == 58999.6467671


def test_transit_build(config, transit_candidate):
    report = build_report(transit_candidate, config)
    assert report.candidate_id == "4bd58fd5-ae5f-538b-b66e-574138934326"
    assert report.assertion_version == 1
    assert report.evidence_hash == (
        "eaa08ed1d04424db77aad1a556660918da8373dd977a10a5118cde51c0adeb4a"
    )
    # §4.8 carries no internal_designation -> null placeholder (R3).
    assert report.identifiers.internal_designation is None
    assert report.identifiers.report_correlation_id is None
    # BJD_TDB -> MJD_TDB conversion (canonical precision).
    assert report.discovery.first_detection_mjd_tdb == 58999.6467671
    assert report.discovery.observatory == "TESS"  # mission doubles as observatory
    assert report.discovery.instrument is None
    assert report.discovery.observer_program is None
    assert report.discovery.discovery_or_rediscovery == "UNRESOLVED_PENDING_REGISTRY_CHECK"
    assert report.position.ra_deg == 84.29121
    assert report.position.dec_deg == -71.3132
    ell = report.position.uncertainty_ellipse_arcsec
    assert ell.major == ell.minor == 0.04  # circular
    assert ell.position_angle_deg == 0.0
    assert report.machine_analysis.real_probability is None  # no real/bogus semantics
    assert report.machine_analysis.anomaly_score is None
    assert report.machine_analysis.provisional_class == "PLANET_CANDIDATE"
    assert report.machine_analysis.model_versions.to_dict() == {"classifier": "transit-vetter-6"}
    assert report.catalog_crossmatches == []  # E2 gap recorded, not invented
    assert report.provenance.replay_manifest_uri == (
        "s3://astra-replay/transits/4bd58fd5/v1.json"
    )
    # §4.6 top-level key set exactly (no invented fields).
    assert set(report.to_dict()) == {
        "schema_version", "report_id", "status", "candidate_id", "assertion_version",
        "evidence_hash", "package_sha256", "identifiers", "report_type", "discovery",
        "position", "photometry", "spectra", "catalog_crossmatches",
        "machine_analysis", "recommended_followup", "provenance", "sign_off",
        "exports", "registry_submission",
    }


def test_transit_rediscovery_mapping(config, transit_candidate):
    report = build_report(transit_with_toi_koi(transit_candidate), config)
    assert report.discovery.discovery_or_rediscovery == "REDISCOVERY"


def test_transit_designation_parameter(config, transit_candidate):
    report = build_report(transit_candidate, config,
                          internal_designation="ASTRA-2026-000005")
    assert report.identifiers.internal_designation == "ASTRA-2026-000005"
    assert report.identifiers.report_correlation_id == "astra-2026-000005-v1"


def test_missing_required_field_raises(config, transient_candidate):
    broken = dict(transient_candidate)
    broken.pop("scores")
    with pytest.raises(BuildError, match="scores.real_probability"):
        build_report(broken, config)


def test_finalize_package_sets_hash(report):
    assert report.package_sha256 is None
    value = finalize_package(report)
    assert report.package_sha256 == value
    assert len(value) == 64
    # The PI fields are nulled inside the hash payload (D3): signing does not
    # change the hash.
    report.sign_off.pi_approver = "pi@example.org"
    report.sign_off.pi_signed_package_sha256 = value
    assert report.package_sha256_value() == value


def test_from_dict_rejects_invented_fields(report):
    from reporting.models import Report

    d = report.to_dict()
    d["invented_field"] = 1
    with pytest.raises(ValueError, match="unknown keys"):
        Report.from_dict(d)
    d2 = report.to_dict()
    del d2["evidence_hash"]
    with pytest.raises(ValueError, match="missing keys"):
        Report.from_dict(d2)