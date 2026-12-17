"""ASTRA discovery-report model - parent §4.6 ``astra.discovery-report.v1`` VERBATIM.

Every field below appears in the §4.6 YAML example; **no field is invented**
(R13). Gaps between §9.1 package content and the §4.6 schema are recorded in
TODO.md rather than filled with invented fields (E2).

Conventions (PHASE2_REPORTING_SCOPE.md D2):

- ``to_dict`` emits every fixed-block key, nulls included (§4.6 shows explicit
  nulls in the DRAFT example). Row shapes follow the §4.6 example convention:
  always-present keys first, optional keys omitted when absent (omit, never
  zero-fill - §4.1).
- ``from_dict`` is strict on the top level and on fixed blocks (exact key
  sets - fabrication guard); row validation rejects unknown keys.
- ``spectra`` has no row shape defined in §4.6 (the example is ``[]``); rows
  are carried unvalidated and the scaffold never emits any (D2).
- ``registry_submission.state`` vocabulary: ``NOT_SUBMITTED`` (§4.6 example),
  then ``SUBMITTING`` / ``ACKNOWLEDGED`` / ``FAILED`` / ``UNKNOWN`` mirroring
  the §2.9 submission states. Only ``NOT_SUBMITTED`` appears in §4.6.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from . import REPORT_SCHEMA_VERSION
from .canonical import canonical_sha256

# ---------------------------------------------------------------- status enum


class ReportStatus(str, Enum):
    """§2.9 report state machine + §9.3 two-step sign-off intermediates."""

    DRAFT = "DRAFT"
    REVIEWER_SIGNED = "REVIEWER_SIGNED"
    PI_SIGNED = "PI_SIGNED"
    APPROVED = "APPROVED"
    SUBMITTING = "SUBMITTING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    NEEDS_REREVIEW = "NEEDS_REREVIEW"


# ---------------------------------------------------------------- row types


@dataclass
class PhotometryRow:
    """§4.6 photometry row. Detection rows carry flux/mag keys; upper-limit
    rows carry an explicit ``flux_njy: null`` + ``limiting_flux_njy_5sigma`` +
    ``measurement_status`` (§4.6 example, rows 1 and 2)."""

    mjd_tdb: float
    filter: str
    is_upper_limit: bool
    flux_njy: float | None = None
    bandpass_version: str | None = None
    flux_error_njy: float | None = None
    mag_ab: float | None = None
    mag_error_ab: float | None = None
    exposure_id: str | None = None
    limiting_flux_njy_5sigma: float | None = None
    measurement_status: str | None = None

    _REQUIRED = ("mjd_tdb", "filter", "flux_njy", "is_upper_limit")
    _ALLOWED = (
        "mjd_tdb", "filter", "bandpass_version", "flux_njy", "flux_error_njy",
        "mag_ab", "mag_error_ab", "is_upper_limit", "exposure_id",
        "limiting_flux_njy_5sigma", "measurement_status",
    )
    _ALWAYS = ("mjd_tdb", "filter", "flux_njy", "is_upper_limit")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "mjd_tdb": self.mjd_tdb,
            "filter": self.filter,
            "flux_njy": self.flux_njy,
            "is_upper_limit": self.is_upper_limit,
        }
        for key in ("bandpass_version", "flux_error_njy", "mag_ab", "mag_error_ab",
                    "exposure_id", "limiting_flux_njy_5sigma", "measurement_status"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PhotometryRow":
        unknown = set(d) - set(cls._ALLOWED)
        if unknown:
            raise ValueError(f"photometry row: unknown keys {sorted(unknown)}")
        for key in cls._REQUIRED:
            if key not in d:
                raise ValueError(f"photometry row: missing required key '{key}'")
        return cls(
            mjd_tdb=float(d["mjd_tdb"]),
            filter=str(d["filter"]),
            flux_njy=None if d["flux_njy"] is None else float(d["flux_njy"]),
            is_upper_limit=bool(d["is_upper_limit"]),
            bandpass_version=d.get("bandpass_version"),
            flux_error_njy=None if d.get("flux_error_njy") is None else float(d["flux_error_njy"]),
            mag_ab=None if d.get("mag_ab") is None else float(d["mag_ab"]),
            mag_error_ab=None if d.get("mag_error_ab") is None else float(d["mag_error_ab"]),
            exposure_id=d.get("exposure_id"),
            limiting_flux_njy_5sigma=(
                None if d.get("limiting_flux_njy_5sigma") is None
                else float(d["limiting_flux_njy_5sigma"])
            ),
            measurement_status=d.get("measurement_status"),
        )


@dataclass
class CatalogMatchRow:
    """§4.6 catalog_crossmatches row. ``identity_result`` ← the source row's
    ``identity_tier`` when present, else ``status`` (reproduces the §4.6
    example exactly: Gaia status NO_MATCH_WITHIN_COVERAGE, NED
    identity_tier NO_MATCH)."""

    catalog: str
    release: str | None
    identity_result: str
    query_manifest_uri: str | None = None
    hypothesis: str | None = None
    object_name: str | None = None

    _REQUIRED = ("catalog", "release", "identity_result")
    _ALLOWED = ("catalog", "release", "query_manifest_uri", "hypothesis",
                "object_name", "identity_result")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "catalog": self.catalog,
            "release": self.release,
            "identity_result": self.identity_result,
        }
        for key in ("query_manifest_uri", "hypothesis", "object_name"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CatalogMatchRow":
        unknown = set(d) - set(cls._ALLOWED)
        if unknown:
            raise ValueError(f"catalog_crossmatches row: unknown keys {sorted(unknown)}")
        for key in cls._REQUIRED:
            if key not in d:
                raise ValueError(f"catalog_crossmatches row: missing required key '{key}'")
        return cls(
            catalog=str(d["catalog"]),
            release=d.get("release"),
            identity_result=str(d["identity_result"]),
            query_manifest_uri=d.get("query_manifest_uri"),
            hypothesis=d.get("hypothesis"),
            object_name=d.get("object_name"),
        )


# ---------------------------------------------------------------- fixed blocks


@dataclass
class UncertaintyEllipse:
    major: float
    minor: float
    position_angle_deg: float

    def to_dict(self) -> dict[str, Any]:
        return {"major": self.major, "minor": self.minor,
                "position_angle_deg": self.position_angle_deg}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "UncertaintyEllipse":
        _strict_keys(d, {"major", "minor", "position_angle_deg"}, "uncertainty_ellipse_arcsec")
        return cls(major=float(d["major"]), minor=float(d["minor"]),
                   position_angle_deg=float(d["position_angle_deg"]))


@dataclass
class ReportIdentifiers:
    internal_designation: str | None
    registry_object_id: str | None
    official_designation: str | None
    report_correlation_id: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "internal_designation": self.internal_designation,
            "registry_object_id": self.registry_object_id,
            "official_designation": self.official_designation,
            "report_correlation_id": self.report_correlation_id,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ReportIdentifiers":
        _strict_keys(d, {"internal_designation", "registry_object_id",
                         "official_designation", "report_correlation_id"}, "identifiers")
        return cls(**{k: d[k] for k in
                      ("internal_designation", "registry_object_id",
                       "official_designation", "report_correlation_id")})


@dataclass
class DiscoveryBlock:
    first_detection_mjd_tdb: float
    observatory: str | None
    instrument: str | None
    observer_program: str | None
    discovery_or_rediscovery: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "first_detection_mjd_tdb": self.first_detection_mjd_tdb,
            "observatory": self.observatory,
            "instrument": self.instrument,
            "observer_program": self.observer_program,
            "discovery_or_rediscovery": self.discovery_or_rediscovery,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DiscoveryBlock":
        _strict_keys(d, {"first_detection_mjd_tdb", "observatory", "instrument",
                         "observer_program", "discovery_or_rediscovery"}, "discovery")
        return cls(
            first_detection_mjd_tdb=float(d["first_detection_mjd_tdb"]),
            observatory=d["observatory"],
            instrument=d["instrument"],
            observer_program=d["observer_program"],
            discovery_or_rediscovery=str(d["discovery_or_rediscovery"]),
        )


@dataclass
class PositionBlock:
    frame: str
    ra_deg: float
    dec_deg: float
    uncertainty_ellipse_arcsec: UncertaintyEllipse

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame": self.frame,
            "ra_deg": self.ra_deg,
            "dec_deg": self.dec_deg,
            "uncertainty_ellipse_arcsec": self.uncertainty_ellipse_arcsec.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PositionBlock":
        _strict_keys(d, {"frame", "ra_deg", "dec_deg", "uncertainty_ellipse_arcsec"},
                     "position")
        return cls(
            frame=str(d["frame"]),
            ra_deg=float(d["ra_deg"]),
            dec_deg=float(d["dec_deg"]),
            uncertainty_ellipse_arcsec=UncertaintyEllipse.from_dict(
                d["uncertainty_ellipse_arcsec"]
            ),
        )


@dataclass
class MachineModelVersions:
    """§4.6 shows {real_bogus, anomaly, classifier}; keys are omitted when the
    source does not provide them (transit source provides only ``classifier``)."""

    real_bogus: str | None = None
    anomaly: str | None = None
    classifier: str | None = None

    _ALLOWED = ("real_bogus", "anomaly", "classifier")

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in
                (("real_bogus", self.real_bogus), ("anomaly", self.anomaly),
                 ("classifier", self.classifier))
                if v is not None}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MachineModelVersions":
        unknown = set(d) - set(cls._ALLOWED)
        if unknown:
            raise ValueError(f"model_versions: unknown keys {sorted(unknown)}")
        return cls(real_bogus=d.get("real_bogus"), anomaly=d.get("anomaly"),
                   classifier=d.get("classifier"))


@dataclass
class MachineAnalysisBlock:
    real_probability: float | None
    anomaly_score: float | None
    provisional_class: str
    model_versions: MachineModelVersions

    def to_dict(self) -> dict[str, Any]:
        return {
            "real_probability": self.real_probability,
            "anomaly_score": self.anomaly_score,
            "provisional_class": self.provisional_class,
            "model_versions": self.model_versions.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MachineAnalysisBlock":
        _strict_keys(d, {"real_probability", "anomaly_score", "provisional_class",
                         "model_versions"}, "machine_analysis")
        return cls(
            real_probability=(
                None if d["real_probability"] is None else float(d["real_probability"])
            ),
            anomaly_score=(
                None if d["anomaly_score"] is None else float(d["anomaly_score"])
            ),
            provisional_class=str(d["provisional_class"]),
            model_versions=MachineModelVersions.from_dict(d["model_versions"]),
        )


@dataclass
class ProvenanceBlock:
    replay_manifest_uri: str | None
    audit_root: str | None

    def to_dict(self) -> dict[str, Any]:
        return {"replay_manifest_uri": self.replay_manifest_uri,
                "audit_root": self.audit_root}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ProvenanceBlock":
        _strict_keys(d, {"replay_manifest_uri", "audit_root"}, "provenance")
        return cls(replay_manifest_uri=d["replay_manifest_uri"],
                   audit_root=d["audit_root"])


@dataclass
class SignOffBlock:
    """§4.6 sign_off - exactly the four document fields. Sign-off RECORDS
    (statement, signed_at, role) are sidecars (D8), never part of the
    document, so they never perturb package_sha256."""

    reviewer: str | None
    reviewer_signed_evidence_hash: str | None
    pi_approver: str | None
    pi_signed_package_sha256: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "reviewer": self.reviewer,
            "reviewer_signed_evidence_hash": self.reviewer_signed_evidence_hash,
            "pi_approver": self.pi_approver,
            "pi_signed_package_sha256": self.pi_signed_package_sha256,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SignOffBlock":
        _strict_keys(d, {"reviewer", "reviewer_signed_evidence_hash", "pi_approver",
                         "pi_signed_package_sha256"}, "sign_off")
        return cls(**{k: d[k] for k in ("reviewer", "reviewer_signed_evidence_hash",
                                        "pi_approver", "pi_signed_package_sha256")})


@dataclass
class ExportsBlock:
    json_uri: str | None
    voevent_uri: str | None
    pdf_uri: str | None

    def to_dict(self) -> dict[str, Any]:
        return {"json_uri": self.json_uri, "voevent_uri": self.voevent_uri,
                "pdf_uri": self.pdf_uri}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ExportsBlock":
        _strict_keys(d, {"json_uri", "voevent_uri", "pdf_uri"}, "exports")
        return cls(**{k: d[k] for k in ("json_uri", "voevent_uri", "pdf_uri")})


@dataclass
class RegistrySubmissionBlock:
    state: str
    submitted_at: str | None
    acknowledged_at: str | None
    receipt_uri: str | None

    def to_dict(self) -> dict[str, Any]:
        return {"state": self.state, "submitted_at": self.submitted_at,
                "acknowledged_at": self.acknowledged_at,
                "receipt_uri": self.receipt_uri}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RegistrySubmissionBlock":
        _strict_keys(d, {"state", "submitted_at", "acknowledged_at", "receipt_uri"},
                     "registry_submission")
        return cls(**{k: d[k] for k in ("state", "submitted_at", "acknowledged_at",
                                        "receipt_uri")})


# ---------------------------------------------------------------- Report


_TOP_LEVEL_KEYS = {
    "schema_version", "report_id", "status", "candidate_id", "assertion_version",
    "evidence_hash", "package_sha256", "identifiers", "report_type", "discovery",
    "position", "photometry", "spectra", "catalog_crossmatches",
    "machine_analysis", "recommended_followup", "provenance", "sign_off",
    "exports", "registry_submission",
}


@dataclass
class Report:
    schema_version: str
    report_id: str
    status: ReportStatus
    candidate_id: str
    assertion_version: int
    evidence_hash: str
    package_sha256: str | None
    identifiers: ReportIdentifiers
    report_type: str
    discovery: DiscoveryBlock
    position: PositionBlock
    photometry: list[PhotometryRow]
    spectra: list[Any]
    catalog_crossmatches: list[CatalogMatchRow]
    machine_analysis: MachineAnalysisBlock
    recommended_followup: list[str]
    provenance: ProvenanceBlock
    sign_off: SignOffBlock
    exports: ExportsBlock
    registry_submission: RegistrySubmissionBlock

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "report_id": self.report_id,
            "status": self.status.value,
            "candidate_id": self.candidate_id,
            "assertion_version": self.assertion_version,
            "evidence_hash": self.evidence_hash,
            "package_sha256": self.package_sha256,
            "identifiers": self.identifiers.to_dict(),
            "report_type": self.report_type,
            "discovery": self.discovery.to_dict(),
            "position": self.position.to_dict(),
            "photometry": [row.to_dict() for row in self.photometry],
            "spectra": list(self.spectra),
            "catalog_crossmatches": [row.to_dict() for row in self.catalog_crossmatches],
            "machine_analysis": self.machine_analysis.to_dict(),
            "recommended_followup": list(self.recommended_followup),
            "provenance": self.provenance.to_dict(),
            "sign_off": self.sign_off.to_dict(),
            "exports": self.exports.to_dict(),
            "registry_submission": self.registry_submission.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Report":
        _strict_keys(d, _TOP_LEVEL_KEYS, "report (top level)")
        status = d["status"]
        return cls(
            schema_version=str(d["schema_version"]),
            report_id=str(d["report_id"]),
            status=ReportStatus(status),
            candidate_id=str(d["candidate_id"]),
            assertion_version=int(d["assertion_version"]),
            evidence_hash=str(d["evidence_hash"]),
            package_sha256=d["package_sha256"],
            identifiers=ReportIdentifiers.from_dict(d["identifiers"]),
            report_type=str(d["report_type"]),
            discovery=DiscoveryBlock.from_dict(d["discovery"]),
            position=PositionBlock.from_dict(d["position"]),
            photometry=[PhotometryRow.from_dict(r) for r in d["photometry"]],
            spectra=list(d["spectra"]),
            catalog_crossmatches=[
                CatalogMatchRow.from_dict(r) for r in d["catalog_crossmatches"]
            ],
            machine_analysis=MachineAnalysisBlock.from_dict(d["machine_analysis"]),
            recommended_followup=[str(x) for x in d["recommended_followup"]],
            provenance=ProvenanceBlock.from_dict(d["provenance"]),
            sign_off=SignOffBlock.from_dict(d["sign_off"]),
            exports=ExportsBlock.from_dict(d["exports"]),
            registry_submission=RegistrySubmissionBlock.from_dict(
                d["registry_submission"]
            ),
        )

    def package_payload(self) -> dict[str, Any]:
        """The document bytes behind ``package_sha256`` (D3): the full report
        with three classes of field nulled:

        - ``package_sha256`` itself - a hash cannot include its own value
          (finalize -> recompute would be circular);
        - ``sign_off.pi_approver`` / ``pi_signed_package_sha256`` - the PI
          cannot sign a hash that includes their own signature;
        - ``status`` - workflow state, not package content. The state machine
          mutates status across the sign-off chain
          (REVIEWER_SIGNED -> PI_SIGNED -> APPROVED); including it would make
          the hash the PI signs stale the moment they sign. Excluding it makes
          the package hash invariant across the whole approval chain, so the
          hash signed at REVIEWER_SIGNED is still the approved-package hash
          at APPROVED (§9.3.4).

        Reviewer fields ARE inside (the reviewer signs the candidate's
        evidence_hash before the package exists, §2.6 order)."""
        payload = self.to_dict()
        payload["package_sha256"] = None
        payload["status"] = None
        payload["sign_off"] = dict(payload["sign_off"])
        payload["sign_off"]["pi_approver"] = None
        payload["sign_off"]["pi_signed_package_sha256"] = None
        return payload

    def package_sha256_value(self) -> str:
        return canonical_sha256(self.package_payload())


def _strict_keys(d: dict[str, Any], allowed: set[str], context: str) -> None:
    if not isinstance(d, dict):
        raise ValueError(f"{context}: expected a mapping, got {type(d).__name__}")
    missing = allowed - set(d)
    if missing:
        raise ValueError(f"{context}: missing keys {sorted(missing)}")
    unknown = set(d) - allowed
    if unknown:
        raise ValueError(f"{context}: unknown keys {sorted(unknown)} (invented fields "
                         f"are rejected - §4.6 verbatim, R13)")