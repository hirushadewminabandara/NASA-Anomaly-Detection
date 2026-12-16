/**
 * Zod schemas (task structure requirement: schemas/candidate.ts).
 *
 * candidateSchema validates the mock candidate records at load time - a
 * malformed fixture fails loudly instead of surfacing as a runtime
 * undefined (E2 discipline: list problems, never guess).
 *
 * reviewActionBodySchema is the SHAPE layer only (task R1/R4 422 path);
 * the semantic layer (enum membership, rationale length, Phase 1
 * unsupported actions) lives in routes/reviewActions.ts so 400 vs 422
 * map exactly to the task contract:
 *   - body not an object / wrong types        -> 422 INVALID_BODY
 *   - rationale missing/empty                 -> 400 MISSING_RATIONALE
 *   - rationale present but <10 or >10000     -> 422 RATIONALE_LENGTH (section 5.3)
 *   - action not in the section 5.3 enum      -> 400 INVALID_ACTION
 *   - RECLASSIFY / REQUEST_FOLLOWUP           -> 422 PHASE1_UNSUPPORTED_ACTION
 */

import { z } from "zod";
import type { CandidateRecord } from "../types";

const priorityInputsSchema = z.object({
  class_utility: z.number(),
  rarity: z.number(),
  urgency: z.number(),
  feasibility: z.number(),
  evidence_quality: z.number(),
});

export const candidateSchema = z.object({
  schema_version: z.string(),
  candidate_id: z.string().min(1),
  object_id: z.string().nullable(),
  assertion_version: z.number().int().min(1),
  internal_designation: z.string().min(1),
  status: z.string().min(1),
  position: z.object({
    ra_icrs_deg: z.number().min(0).max(360),
    dec_icrs_deg: z.number().min(-90).max(90),
    covariance_arcsec2: z.array(z.number()).length(3),
    epoch_mjd_tdb: z.number(),
    healpix_nside64: z.number().int().min(0),
  }),
  detection_summary: z.object({
    survey: z.string(),
    filters: z.array(z.string()),
    independent_exposures: z.number().int().min(1),
    snr_by_exposure: z.array(z.number()),
    combined_snr: z.number(),
    negative_residual: z.boolean(),
    quality_flags: z.array(z.string()),
  }),
  crossmatch: z.object({
    maximum_identity_tier: z.enum(["NO_MATCH", "AMBIGUOUS", "PROBABLE", "CONFIRMED"]),
    known_object_probability: z.number().min(0).max(1),
    coverage_utility: z.number().min(0).max(1),
    required_queries_terminal: z.boolean(),
    solar_system_screen: z.enum([
      "SCREENED_CLEAR",
      "POSSIBLE_MOVING_OBJECT",
      "SCREENING_UNAVAILABLE",
    ]),
    evidence_state: z.enum([
      "COMPLETE",
      "IN_PROGRESS",
      "RETRYING",
      "QUERY_FAILED",
      "INCOMPLETE_EVIDENCE",
      "EVIDENCE_STALE",
    ]),
    catalog_results: z.array(
      z.object({
        catalog: z.string(),
        release: z.string(),
        status: z.string(),
        hypothesis: z.string().optional(),
        identity_tier: z.string().optional(),
        posterior: z.number().optional(),
      }),
    ),
  }),
  scores: z.object({
    real_probability: z.number().min(0).max(1),
    anomaly_score: z.number().min(0).max(1),
    ood_score: z.number().min(0).max(1),
    priority: z.number().min(0).max(1),
    score_semantics_version: z.string(),
  }),
  provisional_classification: z.object({
    label: z.string(),
    conformal_set: z.array(z.string()),
    confidence: z.number(),
    abstained: z.boolean(),
    model_uri: z.string(),
  }),
  evidence: z.object({
    evidence_hash: z.string().regex(/^[0-9a-f]{64}$/),
    evidence_complete: z.boolean(),
    cutout_manifest_uri: z.string(),
    feature_uri: z.string(),
    replay_manifest_uri: z.string(),
  }),
  provenance: z.object({
    run_id: z.string(),
    code_commit: z.string(),
    container_digest: z.string(),
    model_versions: z.object({
      real_bogus: z.string(),
      anomaly: z.string(),
      // Parent §4.5 revision note 6 (Phase 2 Option A): the anomaly
      // module's ood version is tracked at provenance level when present;
      // optional so the Phase 1 web mocks (no ood) keep validating.
      ood: z.string().optional(),
      classifier: z.string(),
    }),
    policy_version: z.string(),
  }),
  review: z.object({
    entity_version: z.number().int().min(1),
    lease_expires_at: z.string().nullable(),
    last_action: z
      .object({
        action: z.string(),
        actor: z.string(),
        at: z.string(),
        audit_event_id: z.string(),
      })
      .nullable(),
    audit_cursor: z.string(),
  }),
  created_at: z.string(),
  updated_at: z.string(),
  // Phase 1 section 4.2 evidence-state fields (top level):
  evidence_state: z.enum([
    "COMPLETE",
    "IN_PROGRESS",
    "RETRYING",
    "QUERY_FAILED",
    "INCOMPLETE_EVIDENCE",
    "EVIDENCE_STALE",
  ]),
  evidence_retry_count: z.number().int().min(0),
  evidence_last_attempt_at: z.string().nullable(),
  evidence_stale_reason: z.string().nullable(),
  // Extension block - Phase 2 Option A: parent §4.5 revision note 2 makes
  // this contract normative. The three Phase 1 core keys stay required
  // (emitted whenever triage has run); the ten module-carried extras are
  // optional and typed exactly as the modules emit them (integration TODO
  // gap-1/gap-11 resolved). Unknown keys are still stripped by zod.
  extension: z.object({
    queue_tier: z.enum(["P0", "P1", "P2", "P3"]),
    priority_inputs: priorityInputsSchema,
    config_hash: z.string().regex(/^[0-9a-f]{64}$/),
    feature_hash: z.string().regex(/^[0-9a-f]{64}$/).optional(),
    model_versions: z
      .object({
        real_bogus: z.string(),
        anomaly: z.string(),
        ood: z.string(),
      })
      .optional(),
    module_config_hashes: z.record(z.string(), z.string()).optional(),
    anomaly_conformal_set: z.array(z.string()).optional(),
    known_but_anomalous: z.boolean().optional(),
    crowded_field_ambiguity: z.boolean().nullable().optional(),
    priority_input_source: z.string().optional(),
    exploration_flag: z.boolean().optional(),
    crossmatch_algorithm_version: z.string().optional(),
    triage_transition_reason: z.string().optional(),
  }),
});

export type CandidateFromSchema = z.infer<typeof candidateSchema>;

// Compile-time drift check: the schema-inferred type must stay assignable
// to the shared interface. If this line fails to compile, types.ts and
// the schema have drifted. (One direction only on purpose: the interface
// types enum-valued fields as plain `string` - the schema is the strict
// validator, the interface the loose contract - so the reverse assignment
// is not valid.)
export const _schemaTypeCheck: (c: CandidateFromSchema) => CandidateRecord = (c) => c;

/** Shape-layer review-action body (see header comment for the 400/422 split). */
export const reviewActionBodySchema = z.object({
  action: z.string(),
  rationale: z.string().optional(),
  entity_version: z.number().int().min(1).optional(),
  evidence_hash: z.string().regex(/^[0-9a-f]{64}$/).optional(),
});

/** Section 5.3 action enum (Phase 1 rejects RECLASSIFY/REQUEST_FOLLOWUP
 *  with 422 PHASE1_UNSUPPORTED_ACTION - Phase 1 spec section 5). */
export const REVIEW_ACTIONS = [
  "CONFIRM_UNIDENTIFIED",
  "REJECT",
  "RECLASSIFY",
  "REQUEST_FOLLOWUP",
] as const;

export const PHASE1_SUPPORTED_ACTIONS = ["CONFIRM_UNIDENTIFIED", "REJECT"] as const;

/** Rationale bounds (section 5.3: minLength 10, maxLength 10000;
 *  Phase 1 spec section 7: 10-10,000 characters). */
export const RATIONALE_MIN = 10;
export const RATIONALE_MAX = 10000;
