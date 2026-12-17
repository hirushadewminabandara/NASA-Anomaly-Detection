-- 0001_initial.sql - ASTRA persistence scaffold: parent section 4.7
-- transactional tables (9). SQLite-adapted per PHASE2_PERSISTENCE_SCOPE.md
-- D1/D3: uuid -> TEXT, jsonb -> TEXT (JSON), timestamptz -> TEXT (ISO-8601),
-- char(64) -> TEXT, double precision -> REAL, integer/bigint -> INTEGER,
-- boolean -> INTEGER (0/1), GENERATED ALWAYS AS IDENTITY -> INTEGER PRIMARY
-- KEY AUTOINCREMENT. Columns, CHECK / UNIQUE / FOREIGN KEY constraints are
-- verbatim from section 4.7. detection_analytics (ClickHouse) is intentionally
-- NOT created - a separate rebuildable analytics store, not the decision
-- authority (scope note D9).

CREATE TABLE candidates (
    candidate_id TEXT PRIMARY KEY,
    object_id TEXT NOT NULL,
    internal_designation TEXT NOT NULL UNIQUE,
    current_version INTEGER NOT NULL,
    current_evidence_hash TEXT NOT NULL,
    state TEXT NOT NULL,
    ra_icrs_deg REAL NOT NULL,
    dec_icrs_deg REAL NOT NULL,
    healpix_nside64 INTEGER NOT NULL,
    known_object_probability REAL,
    anomaly_score REAL,
    priority REAL,
    evidence_complete INTEGER NOT NULL DEFAULT 0,
    supersedes_candidate_id TEXT REFERENCES candidates(candidate_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (ra_icrs_deg >= 0 AND ra_icrs_deg < 360),
    CHECK (dec_icrs_deg >= -90 AND dec_icrs_deg <= 90),
    CHECK (known_object_probability BETWEEN 0 AND 1),
    CHECK (anomaly_score BETWEEN 0 AND 1),
    CHECK (priority BETWEEN 0 AND 1)
);

CREATE TABLE candidate_assertions (
    assertion_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id),
    version INTEGER NOT NULL,
    evidence_hash TEXT NOT NULL,
    run_id TEXT NOT NULL,
    detection_summary TEXT NOT NULL,
    scores TEXT NOT NULL,
    provisional_class TEXT NOT NULL,
    provenance TEXT NOT NULL,
    replay_manifest_uri TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (candidate_id, version),
    UNIQUE (candidate_id, evidence_hash)
);

CREATE TABLE catalog_matches (
    match_id TEXT PRIMARY KEY,
    assertion_id TEXT NOT NULL REFERENCES candidate_assertions(assertion_id),
    catalog_name TEXT NOT NULL,
    catalog_release TEXT NOT NULL,
    catalog_object_id TEXT,
    hypothesis TEXT NOT NULL,
    coverage_status TEXT NOT NULL,
    search_radius_arcsec REAL NOT NULL,
    separation_arcsec REAL,
    propagated_position TEXT,
    likelihood_ratio REAL,
    identity_posterior REAL,
    confidence_tier TEXT NOT NULL,
    query_manifest_uri TEXT NOT NULL,
    response_sha256 TEXT NOT NULL,
    details TEXT NOT NULL,
    CHECK (identity_posterior BETWEEN 0 AND 1)
);

CREATE TABLE triage_state (
    candidate_id TEXT PRIMARY KEY REFERENCES candidates(candidate_id),
    entity_version INTEGER NOT NULL,
    queue_tier TEXT NOT NULL,
    priority REAL NOT NULL,
    lease_owner TEXT,
    lease_expires_at TEXT,
    lease_version INTEGER NOT NULL DEFAULT 0,
    policy_version TEXT NOT NULL,
    explanation_codes TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE review_actions (
    action_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id),
    actor_subject TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action_type TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    entity_version INTEGER NOT NULL,
    evidence_hash TEXT NOT NULL,
    rationale TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (actor_subject, idempotency_key)
);

CREATE TABLE reports (
    report_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id),
    report_version INTEGER NOT NULL,
    state TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    package_json TEXT NOT NULL,
    package_sha256 TEXT,
    correlation_id TEXT NOT NULL UNIQUE,
    registry_report_id TEXT,
    official_designation TEXT,
    receipt_uri TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (candidate_id, report_version)
);

CREATE TABLE report_signoffs (
    signoff_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES reports(report_id),
    signer_subject TEXT NOT NULL,
    signer_role TEXT NOT NULL,
    signed_package_sha256 TEXT NOT NULL,
    statement TEXT NOT NULL,
    signed_at TEXT NOT NULL
);

CREATE TABLE audit_log (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    occurred_at TEXT NOT NULL,
    actor_subject TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    evidence_hash TEXT,
    model_versions TEXT,
    config_hash TEXT,
    payload_uri TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    previous_event_hash TEXT,
    event_hash TEXT NOT NULL UNIQUE,
    merkle_root_id TEXT
);

CREATE TABLE outbox (
    event_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    partition_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    published_at TEXT
);

-- Append-only enforcement (scope note D3). The parent defines TWO logical
-- triggers (audit_log_immutable, review_actions_immutable), each
-- BEFORE UPDATE OR DELETE via one plpgsql function. SQLite has no "UPDATE OR
-- DELETE" trigger event and no plpgsql, so each logical trigger becomes TWO
-- physical triggers (BEFORE UPDATE + BEFORE DELETE), each raising with a
-- message mirroring the parent's reject_append_only_mutation pattern.
-- 2 logical triggers = 4 physical SQLite triggers.

CREATE TRIGGER audit_log_immutable_update
BEFORE UPDATE ON audit_log
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'append-only table audit_log cannot be updated or deleted');
END;

CREATE TRIGGER audit_log_immutable_delete
BEFORE DELETE ON audit_log
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'append-only table audit_log cannot be updated or deleted');
END;

CREATE TRIGGER review_actions_immutable_update
BEFORE UPDATE ON review_actions
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'append-only table review_actions cannot be updated or deleted');
END;

CREATE TRIGGER review_actions_immutable_delete
BEFORE DELETE ON review_actions
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'append-only table review_actions cannot be updated or deleted');
END;