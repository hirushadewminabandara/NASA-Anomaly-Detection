/**
 * Shared types for the ASTRA web scaffold (BFF + frontend).
 *
 * PURE TYPE DECLARATIONS ONLY - no runtime imports - so the frontend can
 * re-export this module (frontend/lib/types.ts) without dragging BFF
 * runtime code into the browser bundle (task R11).
 *
 * Field names mirror, exactly:
 *  - parent ASTRA_Implementation_Architecture.md section 4.5 candidate
 *    record (schema_version, position, detection_summary, crossmatch,
 *    scores, provisional_classification, evidence, provenance, review);
 *  - Phase 1 specification section 4.2 evidence-state fields
 *    (evidence_state, evidence_retry_count, evidence_last_attempt_at,
 *    evidence_stale_reason - top level, triage convention);
 *  - services/crossmatch vocabularies (CoverageState, Hypothesis,
 *    IdentityTier, catalog_object_id, separation_arcsec);
 *  - services/anomaly score semantics (real_probability is the only
 *    *probability field; anomaly_score/ood_score are ranking-only).
 *
 * Fields parent section 4.5 does NOT carry (extension block: queue_tier,
 * priority_inputs, config_hash; evidence_state inside the crossmatch
 * block) are recorded in services/web/TODO.md (E2 policy).
 */

/** Section 4.5 position block. covariance_arcsec2 order (crossmatch TODO):
 *  [var_ra, cov_ra_dec, var_dec] in arcsec^2. */
export interface Position {
  ra_icrs_deg: number;
  dec_icrs_deg: number;
  covariance_arcsec2: number[];
  epoch_mjd_tdb: number;
  healpix_nside64: number;
}

export interface DetectionSummary {
  survey: string;
  filters: string[];
  independent_exposures: number;
  snr_by_exposure: number[];
  combined_snr: number;
  negative_residual: boolean;
  quality_flags: string[];
}

/** Section 4.5 crossmatch.catalog_results entry (MATCHED rows carry
 *  hypothesis/identity_tier/posterior; coverage rows carry status only). */
export interface CatalogResultRow {
  catalog: string;
  release: string;
  status: string;
  search_radius_arcsec?: number;
  query_manifest_uri?: string;
  response_sha256?: string;
  hypothesis?: string;
  identity_tier?: string;
  posterior?: number;
}

/** Cross-match block as embedded in the candidate record. */
export interface CrossmatchBlock {
  maximum_identity_tier: string;
  known_object_probability: number;
  coverage_utility: number;
  required_queries_terminal: boolean;
  solar_system_screen: string;
  evidence_state: string;
  catalog_results: CatalogResultRow[];
}

/** Section 4.5 scores block. anomaly_score is ranking-only (section 6.1);
 *  real_probability is the only calibrated *probability field. */
export interface Scores {
  real_probability: number;
  anomaly_score: number;
  ood_score: number;
  priority: number;
  score_semantics_version: string;
}

export interface ProvisionalClassification {
  label: string;
  conformal_set: string[];
  confidence: number;
  abstained: boolean;
  model_uri: string;
}

export interface EvidenceBlock {
  evidence_hash: string;
  evidence_complete: boolean;
  cutout_manifest_uri: string;
  feature_uri: string;
  replay_manifest_uri: string;
}

export interface ModelVersions {
  real_bogus: string;
  anomaly: string;
  classifier: string;
}

export interface Provenance {
  run_id: string;
  code_commit: string;
  container_digest: string;
  model_versions: ModelVersions;
  policy_version: string;
}

export interface LastAction {
  action: string;
  actor: string;
  at: string;
  audit_event_id: string;
}

export interface ReviewBlock {
  entity_version: number;
  lease_expires_at: string | null;
  last_action: LastAction | null;
  audit_cursor: string;
}

/** Priority-formula inputs C/R/U/F/E (parent section 3.6; NOT in section
 *  4.5 - scaffold extension, TODO.md; field-for-field identical to
 *  services/triage/src/triage/models.py::PriorityInputs). */
export interface PriorityInputs {
  class_utility: number;
  rarity: number;
  urgency: number;
  feasibility: number;
  evidence_quality: number;
}

/** Documented scaffold extension block (fields section 4.5 does not
 *  carry; TODO.md items 1-3). */
export interface CandidateExtension {
  queue_tier: string;
  priority_inputs: PriorityInputs;
  config_hash: string;
}

/** Full candidate record: section 4.5 blocks + Phase 1 section 4.2
 *  evidence-state fields + the extension block. */
export interface CandidateRecord {
  schema_version: string;
  candidate_id: string;
  object_id: string | null;
  assertion_version: number;
  internal_designation: string;
  status: string;
  position: Position;
  detection_summary: DetectionSummary;
  crossmatch: CrossmatchBlock;
  scores: Scores;
  provisional_classification: ProvisionalClassification;
  evidence: EvidenceBlock;
  provenance: Provenance;
  review: ReviewBlock;
  created_at: string;
  updated_at: string;
  // Phase 1 section 4.2 (top level, triage convention):
  evidence_state: string;
  evidence_retry_count: number;
  evidence_last_attempt_at: string | null;
  evidence_stale_reason: string | null;
  // scaffold extension (TODO.md):
  extension: CandidateExtension;
}

/** List-screen row (Phase 1 section 7 columns + task R4 fields). */
export interface CandidateSummary {
  candidate_id: string;
  internal_designation: string;
  status: string;
  position: { ra_icrs_deg: number; dec_icrs_deg: number };
  scores: { priority: number; anomaly_score: number; real_probability: number };
  maximum_identity_tier: string;
  evidence_state: string;
  survey: string;
  created_at: string;
  queue_tier: string;
  entity_version: number;
}

/** R8 catalog-match table row (services/crossmatch vocabulary). */
export interface CatalogMatchRow {
  catalog: string;
  release: string;
  status: string;
  catalog_object_id: string | null;
  separation_arcsec: number | null;
  hypothesis: string | null;
  identity_tier: string;
  posterior: number;
}

/** R7 light-curve point. */
export interface LightCurvePoint {
  time_mjd: number;
  flux_njy: number;
  flux_err_njy: number;
}

/** services/crossmatch CrossMatchResult contract shape (block + version). */
export interface CrossmatchResultBlock extends CrossmatchBlock {
  algorithm_version: string;
}

/** GET /api/v1/candidates/{id} response (Phase 1 spec section 5: current
 *  candidate + ETag + assertion version + evidence state/hash + matches +
 *  scores + cutout references + provenance). The scores/provenance/
 *  evidence blocks live inside `candidate` (section 4.5); the companion
 *  R7/R8 datasets are served alongside. */
export interface CandidateDetailResponse {
  candidate: CandidateRecord;
  matches: CatalogMatchRow[];
  crossmatch_result: CrossmatchResultBlock | null;
  lightcurve: LightCurvePoint[];
  cutouts: { science: string; reference: string; difference: string };
}

/** GET /api/v1/candidates response. Superset of both contracts:
 *  task R1 {items, next_cursor, total} and parent section 5.3
 *  {data, page{next_cursor, limit, filter_hash}} (TODO.md item 6). */
export interface CandidateListResponse {
  items: CandidateSummary[];
  data: CandidateSummary[];
  next_cursor: string | null;
  total: number;
  page: { next_cursor: string | null; limit: number; filter_hash: string };
}

/** POST review-action request body (task R1 minimal shape; parent section
 *  5.3 additionally allows entity_version/evidence_hash - accepted and
 *  validated against current state when present; TODO.md item 7). */
export interface ReviewActionRequestBody {
  action: string;
  rationale?: string;
  entity_version?: number;
  evidence_hash?: string;
}

/** POST review-action 201 body. Superset of task R1 {candidate,
 *  new_etag, audit_event_id} and parent section 5.3 ReviewActionResult
 *  {action_id, candidate_id, state, entity_version, evidence_hash,
 *  audit_event_id} (TODO.md item 5). */
export interface ReviewActionResultBody {
  action_id: string;
  candidate_id: string;
  state: string;
  entity_version: number;
  evidence_hash: string;
  audit_event_id: string;
  candidate: CandidateRecord;
  new_etag: string;
}

/** application/problem+json error body (parent section 5.1). */
export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
  code: string;
  trace_id: string;
  [key: string]: unknown;
}

/** Session-derived request actor (Phase 2 Option C; replaces the Phase 1
 *  DevActor stub - PHASE2_OIDC_SCOPE.md D1/D4). The actor comes only from
 *  the server-side session; roles are mapped from OIDC claims (D4). */
export interface Actor {
  subject: string;
  roles: string[];
  email?: string;
  name?: string;
}
