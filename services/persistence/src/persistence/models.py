"""Row models for the parent section 4.7 transactional tables.

One dataclass per table. Field names mirror section 4.7 verbatim (no invented
columns); SQLite type mappings per PHASE2_PERSISTENCE_SCOPE.md D1:
uuid -> str, jsonb -> dict/Any (serialized to TEXT), timestamptz -> str
(ISO-8601), char(64) -> str, double precision -> float, integer/bigint -> int,
boolean -> bool. ``evidence_hash`` values are STORED as passed in (R14) - this
package never computes them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Candidate:
    """candidates table (section 4.7)."""

    candidate_id: str
    object_id: str
    internal_designation: str
    current_version: int
    current_evidence_hash: str
    state: str
    ra_icrs_deg: float
    dec_icrs_deg: float
    healpix_nside64: int
    created_at: str
    updated_at: str
    known_object_probability: float | None = None
    anomaly_score: float | None = None
    priority: float | None = None
    evidence_complete: bool = False
    supersedes_candidate_id: str | None = None


@dataclass
class CandidateAssertion:
    """candidate_assertions table (immutable, versioned)."""

    assertion_id: str
    candidate_id: str
    version: int
    evidence_hash: str
    run_id: str
    detection_summary: dict[str, Any]
    scores: dict[str, Any]
    provisional_class: dict[str, Any]
    provenance: dict[str, Any]
    replay_manifest_uri: str
    created_at: str


@dataclass
class CatalogMatch:
    """catalog_matches table (per-catalog crossmatch result for an assertion)."""

    match_id: str
    assertion_id: str
    catalog_name: str
    catalog_release: str
    hypothesis: str
    coverage_status: str
    search_radius_arcsec: float
    confidence_tier: str
    query_manifest_uri: str
    response_sha256: str
    details: dict[str, Any]
    catalog_object_id: str | None = None
    separation_arcsec: float | None = None
    propagated_position: dict[str, Any] | None = None
    likelihood_ratio: float | None = None
    identity_posterior: float | None = None


@dataclass
class TriageState:
    """triage_state table (entity_version + lease CAS)."""

    candidate_id: str
    entity_version: int
    queue_tier: str
    priority: float
    policy_version: str
    explanation_codes: Any
    updated_at: str
    lease_owner: str | None = None
    lease_expires_at: str | None = None
    lease_version: int = 0


@dataclass
class ReviewAction:
    """review_actions table (append-only)."""

    action_id: str
    candidate_id: str
    actor_subject: str
    actor_role: str
    action_type: str
    to_state: str
    entity_version: int
    evidence_hash: str
    rationale: str
    idempotency_key: str
    created_at: str
    from_state: str | None = None


@dataclass
class Report:
    """reports table."""

    report_id: str
    candidate_id: str
    report_version: int
    state: str
    evidence_hash: str
    package_json: dict[str, Any]
    correlation_id: str
    created_at: str
    updated_at: str
    package_sha256: str | None = None
    registry_report_id: str | None = None
    official_designation: str | None = None
    receipt_uri: str | None = None


@dataclass
class ReportSignoff:
    """report_signoffs table."""

    signoff_id: str
    report_id: str
    signer_subject: str
    signer_role: str
    signed_package_sha256: str
    statement: str
    signed_at: str


@dataclass
class AuditEvent:
    """audit_log table (append-only hash chain)."""

    event_id: str
    occurred_at: str
    actor_subject: str
    action: str
    entity_type: str
    entity_id: str
    payload_uri: str
    payload_sha256: str
    previous_event_hash: str | None = None
    event_hash: str | None = None  # computed by AuditRepository.append_audit (D7)
    evidence_hash: str | None = None
    model_versions: dict[str, Any] | None = None
    config_hash: str | None = None
    merkle_root_id: str | None = None
    sequence: int | None = None


@dataclass
class OutboxEvent:
    """outbox table (transactional handoff to a future Kafka publisher)."""

    event_id: str
    topic: str
    partition_key: str
    payload: dict[str, Any]
    created_at: str
    published_at: str | None = None