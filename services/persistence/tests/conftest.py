"""Shared pytest fixtures + builders for the persistence scaffold suite.

Two backends are exercised through one parameterized ``repos`` fixture (a
``RepoBundle`` of all eight repositories), so repository tests run the SAME
logic against the SQLite and in-memory backends - the parity guarantee (R10).
Backend-specific tests (migration DDL, raw-SQL append-only triggers, outbox
transaction atomicity) use ``sqlite_conn`` / ``backend`` directly.

No network, no live DB server: every test uses a fresh SQLite temp file
(``tmp_path``) or the in-memory backend.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest

from persistence.db import connect
from persistence.in_memory import InMemoryBackend
from persistence.migrations import apply_migrations
from persistence.models import (
    AuditEvent,
    Candidate,
    CandidateAssertion,
    CatalogMatch,
    Report,
    ReportSignoff,
    ReviewAction,
    TriageState,
)
from persistence.repositories.audit_repo import InMemoryAuditRepository, SqliteAuditRepository
from persistence.repositories.assertion_repo import (
    InMemoryCandidateAssertionRepository,
    SqliteCandidateAssertionRepository,
)
from persistence.repositories.candidate_repo import (
    InMemoryCandidateRepository,
    SqliteCandidateRepository,
)
from persistence.repositories.catalog_match_repo import (
    InMemoryCatalogMatchRepository,
    SqliteCatalogMatchRepository,
)
from persistence.repositories.outbox_repo import InMemoryOutboxRepository, SqliteOutboxRepository
from persistence.repositories.report_repo import InMemoryReportRepository, SqliteReportRepository
from persistence.repositories.review_action_repo import (
    InMemoryReviewActionRepository,
    SqliteReviewActionRepository,
)
from persistence.repositories.triage_state_repo import (
    InMemoryTriageStateRepository,
    SqliteTriageStateRepository,
)

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

#: Deterministic timestamp for builder defaults (timestamptz mapping).
TS = "2026-01-01T00:00:00+00:00"


def H64(seed: str) -> str:
    """A deterministic 64-char hex digest (char(64) evidence/hash values).

    Used only to supply STORED hash values in tests - the persistence layer
    never computes evidence_hash itself (R14).
    """
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# backends
# --------------------------------------------------------------------------
@pytest.fixture
def sqlite_conn(tmp_path: Path):
    """A migrated SQLite connection on a fresh temp file (foreign_keys ON)."""
    conn = connect(tmp_path / "test.sqlite3", pragmas={"foreign_keys": True})
    apply_migrations(conn, MIGRATIONS_DIR)
    yield conn
    conn.close()


@pytest.fixture
def backend() -> InMemoryBackend:
    return InMemoryBackend()


# --------------------------------------------------------------------------
# builders (deterministic defaults + overrides)
# --------------------------------------------------------------------------
def make_candidate(candidate_id: str = "cand-0001", **ov) -> Candidate:
    base = dict(
        candidate_id=candidate_id,
        object_id=f"obj-{candidate_id}",
        internal_designation=f"ASTRA-2026-{candidate_id}",
        current_version=1,
        current_evidence_hash=H64(f"evidence-{candidate_id}"),
        state="INGESTED",
        ra_icrs_deg=123.456,
        dec_icrs_deg=-6.789,
        healpix_nside64=123456789,
        known_object_probability=0.01,
        anomaly_score=0.92,
        priority=0.75,
        evidence_complete=True,
        supersedes_candidate_id=None,
        created_at=TS,
        updated_at=TS,
    )
    base.update(ov)
    return Candidate(**base)


def make_assertion(candidate_id: str = "cand-0001", version: int = 1, **ov) -> CandidateAssertion:
    base = dict(
        assertion_id=f"assert-{candidate_id}-v{version}",
        candidate_id=candidate_id,
        version=version,
        evidence_hash=H64(f"evidence-{candidate_id}-v{version}"),
        run_id=f"run-{candidate_id}-{version}",
        detection_summary={"n_epochs": 12, "peak_sigma": 9.1},
        scores={"anomaly": 0.92, "known_object": 0.01},
        provisional_class={"label": "UNIDENTIFIED", "confidence": 0.4},
        provenance={"pipeline": "astra-test", "stage": "anomaly"},
        replay_manifest_uri=f"replay://manifests/{candidate_id}/{version}",
        created_at=TS,
    )
    base.update(ov)
    return CandidateAssertion(**base)


def make_catalog_match(assertion_id: str = "assert-cand-0001-v1", match_id: str = "match-1", **ov) -> CatalogMatch:
    base = dict(
        match_id=match_id,
        assertion_id=assertion_id,
        catalog_name="gaia_dr4",
        catalog_release="DR4",
        catalog_object_id=None,
        hypothesis="unmodeled",
        coverage_status="covered",
        search_radius_arcsec=2.0,
        separation_arcsec=None,
        propagated_position=None,
        likelihood_ratio=None,
        identity_posterior=None,
        confidence_tier="low",
        query_manifest_uri=f"query://gaia/{match_id}",
        response_sha256=H64(f"resp-{match_id}"),
        details={"rows_returned": 0},
    )
    base.update(ov)
    return CatalogMatch(**base)


def make_triage_state(candidate_id: str = "cand-0001", **ov) -> TriageState:
    base = dict(
        candidate_id=candidate_id,
        entity_version=1,
        queue_tier="T2",
        priority=0.75,
        lease_owner=None,
        lease_expires_at=None,
        lease_version=0,
        policy_version="policy-2026.1",
        explanation_codes=["high_anomaly", "no_catalog_match"],
        updated_at=TS,
    )
    base.update(ov)
    return TriageState(**base)


def make_review_action(candidate_id: str = "cand-0001", idempotency_key: str = "***", **ov) -> ReviewAction:
    base = dict(
        action_id=f"action-{candidate_id}-{idempotency_key}",
        candidate_id=candidate_id,
        actor_subject="reviewer-1",
        actor_role="reviewer",
        action_type="CONFIRM",
        from_state="NEW",
        to_state="CONFIRMED_UNIDENTIFIED",
        entity_version=1,
        evidence_hash=H64(f"evidence-{candidate_id}"),
        rationale="light curve is a real transient",
        idempotency_key=idempotency_key,
        created_at=TS,
    )
    base.update(ov)
    return ReviewAction(**base)


def make_report(candidate_id: str = "cand-0001", report_version: int = 1, **ov) -> Report:
    base = dict(
        report_id=f"report-{candidate_id}-v{report_version}",
        candidate_id=candidate_id,
        report_version=report_version,
        state="REPORT_DRAFT",
        evidence_hash=H64(f"evidence-{candidate_id}"),
        package_json={"title": "A candidate transit", "figures": []},
        correlation_id=f"corr-{candidate_id}-v{report_version}",
        created_at=TS,
        updated_at=TS,
    )
    base.update(ov)
    return Report(**base)


def make_signoff(report_id: str = "report-cand-0001-v1", **ov) -> ReportSignoff:
    base = dict(
        signoff_id=f"signoff-{report_id}-1",
        report_id=report_id,
        signer_subject="scientist-1",
        signer_role="scientist",
        signed_package_sha256=H64(f"package-{report_id}"),
        statement="I confirm the science content of this report.",
        signed_at=TS,
    )
    base.update(ov)
    return ReportSignoff(**base)


def make_audit_event(event_id: str = "evt-0001", action: str = "candidate.created", **ov) -> AuditEvent:
    base = dict(
        event_id=event_id,
        occurred_at=TS,
        actor_subject="system",
        action=action,
        entity_type="candidate",
        entity_id="cand-0001",
        evidence_hash=H64("evidence-cand-0001"),
        model_versions=None,
        config_hash=H64("config"),
        payload_uri=f"audit://payloads/{event_id}",
        payload_sha256=H64(f"payload-{event_id}"),
    )
    base.update(ov)
    return AuditEvent(**base)


@pytest.fixture
def sample_candidate() -> dict:
    """The candidates-table-shaped fixture JSON (loaded raw)."""
    return json.loads((FIXTURES_DIR / "sample_candidate.json").read_text(encoding="utf-8"))


@pytest.fixture
def sample_candidate_model(sample_candidate: dict) -> Candidate:
    return Candidate(**sample_candidate)


# --------------------------------------------------------------------------
# repo bundle (all eight repos for one backend)
# --------------------------------------------------------------------------
@dataclass
class RepoBundle:
    kind: str
    candidates: object
    assertions: object
    catalog_matches: object
    triage_state: object
    review_actions: object
    reports: object
    audit: object
    outbox: object
    conn: sqlite3.Connection | None = None
    backend: InMemoryBackend | None = None


def _sqlite_bundle(conn: sqlite3.Connection) -> RepoBundle:
    return RepoBundle(
        kind="sqlite", conn=conn,
        candidates=SqliteCandidateRepository(conn),
        assertions=SqliteCandidateAssertionRepository(conn),
        catalog_matches=SqliteCatalogMatchRepository(conn),
        triage_state=SqliteTriageStateRepository(conn),
        review_actions=SqliteReviewActionRepository(conn),
        reports=SqliteReportRepository(conn),
        audit=SqliteAuditRepository(conn),
        outbox=SqliteOutboxRepository(conn),
    )


def _inmemory_bundle(b: InMemoryBackend) -> RepoBundle:
    return RepoBundle(
        kind="in_memory", backend=b,
        candidates=InMemoryCandidateRepository(b),
        assertions=InMemoryCandidateAssertionRepository(b),
        catalog_matches=InMemoryCatalogMatchRepository(b),
        triage_state=InMemoryTriageStateRepository(b),
        review_actions=InMemoryReviewActionRepository(b),
        reports=InMemoryReportRepository(b),
        audit=InMemoryAuditRepository(b),
        outbox=InMemoryOutboxRepository(b),
    )


@pytest.fixture(params=["sqlite", "in_memory"])
def repos(request, sqlite_conn, backend) -> RepoBundle:
    """All eight repositories for one backend; parameterized over both."""
    if request.param == "sqlite":
        return _sqlite_bundle(sqlite_conn)
    return _inmemory_bundle(backend)