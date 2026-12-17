"""Build a §4.6 Report from a candidate record.

Accepts BOTH source schemas (R3):

- ``astra.candidate.v1`` (§4.5) - the transient candidate from the
  crossmatch/triage flow.
- ``astra.transit-candidate.v1`` (§4.8) - the transit candidate from the
  exoplanet track (optional source; PHASE2_EXOPLANET_SCOPE.md D9).

The field map is recorded verbatim in PHASE2_REPORTING_SCOPE.md §3. Fields
the source does not provide become null placeholders (R3); fields §4.6 does
not define are NEVER invented (R13) - the §9.1-vs-§4.6 gaps live in TODO.md.

Determinism: ``report_id`` is a UUIDv5 derivation (§4.1 pattern) over
candidate_id + assertion_version; derived floats (uncertainty ellipse,
BJD->MJD conversion) are rounded to canonical precision so the JSON
round-trip is identity-stable (D3).
"""

from __future__ import annotations

import math
import uuid
from typing import Any

from .canonical import canonical_float
from .config import ReportingConfig
from .models import (
    CatalogMatchRow,
    DiscoveryBlock,
    ExportsBlock,
    MachineAnalysisBlock,
    MachineModelVersions,
    PositionBlock,
    ProvenanceBlock,
    Report,
    ReportIdentifiers,
    ReportStatus,
    RegistrySubmissionBlock,
    SignOffBlock,
    UncertaintyEllipse,
)

SCHEMA_TRANSIENT = "astra.candidate.v1"
SCHEMA_TRANSIT = "astra.transit-candidate.v1"

# §4.1 derivation pattern (NAMESPACE_OID + service prefix + identity inputs).
_REPORT_ID_NAMESPACE = uuid.NAMESPACE_OID
_REPORT_ID_PREFIX = "astra-reporting:report:v1:"

# BJD_TDB -> MJD_TDB offset (parent §4.1: times retain time scale).
_BJD_TO_MJD_OFFSET = 2400000.5


class BuildError(ValueError):
    """Raised when the source candidate is missing required fields or has an
    unsupported schema_version."""


def detect_source(candidate: dict[str, Any]) -> str:
    """Return ``transient`` or ``transit`` for a candidate record."""
    schema = candidate.get("schema_version")
    if schema == SCHEMA_TRANSIENT:
        return "transient"
    if schema == SCHEMA_TRANSIT:
        return "transit"
    raise BuildError(
        f"unsupported candidate schema_version {schema!r} "
        f"(expected {SCHEMA_TRANSIENT} or {SCHEMA_TRANSIT})"
    )


def derive_report_id(candidate_id: str, assertion_version: int) -> str:
    """Deterministic UUIDv5 report identity (§4.1 pattern)."""
    key = f"{_REPORT_ID_PREFIX}{candidate_id}:v{assertion_version}"
    return str(uuid.uuid5(_REPORT_ID_NAMESPACE, key))


def bjd_to_mjd_tdb(epoch_bjd_tdb: float) -> float:
    """BJD_TDB -> MJD_TDB at canonical precision (D3)."""
    return canonical_float(float(epoch_bjd_tdb) - _BJD_TO_MJD_OFFSET)


def eigen_ellipse(cov: list[float]) -> UncertaintyEllipse:
    """1σ uncertainty ellipse from a 2x2 covariance.

    §4.5 carries ``covariance_arcsec2`` as a 3-vector with NO documented
    element order; the scaffold assumes ``[var_ra, cov_ra_dec, var_dec]``
    (recorded in TODO.md as a parent-schema gap). major/minor are the 1σ
    eigenvalue square roots; position_angle_deg is the major-axis eigenvector
    angle (east of north is NOT assumed - plain atan2 mod 180, documented).
    Derived values are rounded to canonical precision (D3).
    """
    if len(cov) != 3:
        raise BuildError(f"covariance_arcsec2 must have 3 elements, got {len(cov)}")
    var_ra, cov_ra_dec, var_dec = (float(c) for c in cov)
    if var_ra < 0 or var_dec < 0:
        raise BuildError("covariance_arcsec2 variances must be >= 0")
    trace = var_ra + var_dec
    disc = math.sqrt(max(trace * trace - 4.0 * (var_ra * var_dec - cov_ra_dec ** 2), 0.0))
    lam_max = (trace + disc) / 2.0
    lam_min = max((trace - disc) / 2.0, 0.0)
    major = canonical_float(math.sqrt(max(lam_max, 0.0)))
    minor = canonical_float(math.sqrt(lam_min))
    # Major-axis eigenvector: (a - λ)v_x + c v_y = 0  ->  v = (c, λ - a).
    vx, vy = cov_ra_dec, lam_max - var_ra
    if abs(vx) < 1e-15 and abs(vy) < 1e-15:
        pa = 0.0 if var_ra >= var_dec else 90.0
    else:
        pa = math.degrees(math.atan2(vy, vx)) % 180.0
    return UncertaintyEllipse(
        major=major, minor=minor, position_angle_deg=canonical_float(pa)
    )


def _req(d: dict[str, Any], path: str) -> Any:
    """Fetch a required dotted path or raise BuildError listing the gap."""
    node: Any = d
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node or node[part] is None:
            raise BuildError(f"candidate record missing required field '{path}'")
        node = node[part]
    return node


def _opt(d: dict[str, Any], path: str) -> Any:
    node: Any = d
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _correlation_id(internal_designation: str | None, assertion_version: int) -> str | None:
    """§4.6 pattern: lower(designation) + '-v' + assertion_version."""
    if internal_designation is None:
        return None
    return f"{internal_designation.lower()}-v{assertion_version}"


def _draft_blocks(report_type: str) -> dict[str, Any]:
    """The §4.6 DRAFT-state blocks: null sign-offs/exports, NOT_SUBMITTED."""
    return {
        "identifiers": ReportIdentifiers(
            internal_designation=None, registry_object_id=None,
            official_designation=None, report_correlation_id=None,
        ),
        "sign_off": SignOffBlock(
            reviewer=None, reviewer_signed_evidence_hash=None,
            pi_approver=None, pi_signed_package_sha256=None,
        ),
        "exports": ExportsBlock(json_uri=None, voevent_uri=None, pdf_uri=None),
        "registry_submission": RegistrySubmissionBlock(
            state="NOT_SUBMITTED", submitted_at=None, acknowledged_at=None,
            receipt_uri=None,
        ),
    }


def build_report(
    candidate: dict[str, Any],
    config: ReportingConfig,
    *,
    internal_designation: str | None = None,
) -> Report:
    """Build a DRAFT §4.6 Report from a §4.5 or §4.8 candidate record.

    ``internal_designation`` supplies the designation when the source does not
    carry one (the §4.8 transit record has no designation field; §4.5 does).
    The returned report is DRAFT with ``package_sha256 = None``; finalize the
    package via the export/preview step (§2.6) before PI sign-off.
    """
    source = detect_source(candidate)
    candidate_id = str(_req(candidate, "candidate_id"))
    assertion_version = int(_req(candidate, "assertion_version"))

    blocks = _draft_blocks(config.report.report_type)
    identifiers: ReportIdentifiers = blocks["identifiers"]
    designation = internal_designation if internal_designation is not None else (
        _opt(candidate, "internal_designation")
    )
    identifiers.internal_designation = designation
    identifiers.report_correlation_id = _correlation_id(designation, assertion_version)
    # registry_object_id / official_designation stay null until the real
    # registry returns them (human-only submission, D11).

    if source == "transient":
        evidence_hash = str(_req(candidate, "evidence.evidence_hash"))
        discovery = DiscoveryBlock(
            first_detection_mjd_tdb=canonical_float(
                float(_req(candidate, "position.epoch_mjd_tdb"))
            ),
            observatory=config.report.defaults.observatory,
            instrument=config.report.defaults.instrument,
            observer_program=config.report.defaults.observer_program,
            discovery_or_rediscovery=config.report.discovery_or_rediscovery_pending,
        )
        covariance = _req(candidate, "position.covariance_arcsec2")
        if not isinstance(covariance, list):
            raise BuildError("position.covariance_arcsec2 must be a 3-element list")
        position = PositionBlock(
            frame="ICRS",
            ra_deg=canonical_float(float(_req(candidate, "position.ra_icrs_deg"))),
            dec_deg=canonical_float(float(_req(candidate, "position.dec_icrs_deg"))),
            uncertainty_ellipse_arcsec=eigen_ellipse([float(c) for c in covariance]),
        )
        catalog_rows = [
            CatalogMatchRow(
                catalog=str(row["catalog"]),
                release=row.get("release"),
                identity_result=str(row.get("identity_tier") or row.get("status")),
                query_manifest_uri=row.get("query_manifest_uri"),
                hypothesis=row.get("hypothesis"),
                object_name=row.get("object_name"),
            )
            for row in (_opt(candidate, "crossmatch.catalog_results") or [])
        ]
        model_versions = MachineModelVersions(
            real_bogus=_opt(candidate, "provenance.model_versions.real_bogus"),
            anomaly=_opt(candidate, "provenance.model_versions.anomaly"),
            classifier=_opt(candidate, "provenance.model_versions.classifier"),
        )
        machine_analysis = MachineAnalysisBlock(
            # §4.5 scores are normative for the transient source: missing
            # values raise BuildError, never silent nulls.
            real_probability=canonical_float(float(_req(candidate, "scores.real_probability"))),
            anomaly_score=canonical_float(float(_req(candidate, "scores.anomaly_score"))),
            provisional_class=str(_req(candidate, "provisional_classification.label")),
            model_versions=model_versions,
        )
        provenance = ProvenanceBlock(
            replay_manifest_uri=_opt(candidate, "evidence.replay_manifest_uri"),
            # No audit store in the scaffold; null placeholder (TODO.md).
            audit_root=None,
        )
    else:  # transit (§4.8)
        evidence_hash = str(_req(candidate, "evidence_hash"))
        toi_koi = bool(_opt(candidate, "registry.toi_koi_match"))
        discovery = DiscoveryBlock(
            first_detection_mjd_tdb=bjd_to_mjd_tdb(_req(candidate, "search.epoch_bjd_tdb")),
            # §4.8 carries no observatory field; the mission string doubles as
            # the observatory identity (TESS/Kepler/K2 are observatory missions).
            observatory=_opt(candidate, "target.mission"),
            instrument=None,
            observer_program=None,
            discovery_or_rediscovery=(
                config.report.discovery_or_rediscovery_rediscovery if toi_koi
                else config.report.discovery_or_rediscovery_pending
            ),
        )
        uncertainty = canonical_float(float(_req(candidate, "target.position_uncertainty_arcsec")))
        position = PositionBlock(
            frame="ICRS",
            ra_deg=canonical_float(float(_req(candidate, "target.ra_icrs_deg"))),
            dec_deg=canonical_float(float(_req(candidate, "target.dec_icrs_deg"))),
            # Circular uncertainty: major = minor = σ, PA undefined -> 0.0.
            uncertainty_ellipse_arcsec=UncertaintyEllipse(
                major=uncertainty, minor=uncertainty, position_angle_deg=0.0
            ),
        )
        # §4.6 identity_result vocabulary is not demonstrated for registry
        # posteriors - recorded in TODO.md rather than invented (E2).
        catalog_rows: list[CatalogMatchRow] = []
        machine_analysis = MachineAnalysisBlock(
            # The transit track has no real/bogus semantics; the disposition
            # probability stays in the §4.8 record (null placeholders, R3).
            real_probability=None,
            anomaly_score=None,
            provisional_class=str(_req(candidate, "vetting.disposition")),
            model_versions=MachineModelVersions(
                classifier=_opt(candidate, "vetting.model_version"),
            ),
        )
        provenance = ProvenanceBlock(
            replay_manifest_uri=_opt(candidate, "replay_manifest_uri"),
            audit_root=None,
        )

    return Report(
        schema_version="astra.discovery-report.v1",
        report_id=derive_report_id(candidate_id, assertion_version),
        status=ReportStatus.DRAFT,
        candidate_id=candidate_id,
        assertion_version=assertion_version,
        evidence_hash=evidence_hash,
        package_sha256=None,
        # identifiers comes from **blocks (the same mutated object).
        report_type=config.report.report_type,
        discovery=discovery,
        position=position,
        photometry=[],  # §4.5/§4.8 carry no photometry rows (D2, TODO.md)
        spectra=[],     # no §4.6 row shape defined; scaffold emits none
        catalog_crossmatches=catalog_rows,
        machine_analysis=machine_analysis,
        recommended_followup=[],  # narrative supplied at review (D9, TODO.md)
        provenance=provenance,
        **blocks,
    )


def finalize_package(report: Report) -> str:
    """Compute + store ``package_sha256`` (D3). Called by the export/preview
    step (§2.6) after the exports block is populated; the PI then signs this
    exact hash."""
    report.package_sha256 = report.package_sha256_value()
    return report.package_sha256