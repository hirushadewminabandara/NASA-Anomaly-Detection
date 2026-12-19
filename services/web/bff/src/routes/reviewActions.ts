/**
 * Review-action route (task R1/R2/R3/R5, Phase 1 spec section 5).
 *
 *   POST /api/v1/candidates/:id/review-actions
 *     headers: If-Match (required, quoted entity version),
 *              Idempotency-Key (required, UUID)
 *     body:    {action: "CONFIRM_UNIDENTIFIED" | "REJECT", rationale: string}
 *     201:     {candidate, new_etag, audit_event_id, ...}
 *     400:     missing rationale / invalid action / missing headers
 *     404:     unknown candidate
 *     409:     stale ETag (body carries the current candidate + ETag),
 *              invalid state transition, or idempotency conflict
 *     422:     invalid body shape / rationale length out of bounds /
 *              Phase 1-unsupported action (RECLASSIFY, REQUEST_FOLLOWUP)
 *
 * Validation order (matters for the tests):
 *   1. headers present + well-formed          -> 400
 *   2. body shape (zod)                       -> 422
 *   3. action enum membership                 -> 400 / 422 (Phase 1)
 *   4. rationale presence + length            -> 400 / 422
 *   5. candidate exists                       -> 404
 *   6. Idempotency-Key replay / conflict      -> cached 201 / 409
 *   7. If-Match vs current entity_version     -> 409 stale
 *   8. state transition legality              -> 409 invalid transition
 *   9. commit (mutate store, cache response)  -> 201
 *
 * Idempotency (task R3): the cache key is (actor subject, Idempotency-Key).
 * Same pair + canonically-equal body replays the cached 201 verbatim;
 * same pair + different body is a 409 IDEMPOTENCY_CONFLICT.
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { randomUUID, createHash } from "node:crypto";
import type { CandidateSource, ReviewJournal } from "../sources/types";
import { sendProblem } from "../lib/problem";
import { REVIEW_ROLES } from "../config";
import {
  reviewActionBodySchema,
  REVIEW_ACTIONS,
  PHASE1_SUPPORTED_ACTIONS,
  RATIONALE_MAX,
  RATIONALE_MIN,
} from "../schemas/candidate";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ETAG_RE = /^"(\d+)"$/;

/** Canonical JSON: object keys sorted, so semantically-equal bodies hash
 *  identically regardless of key order (Appendix B.3 discipline). */
function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) {
    return `[${value.map(canonicalJson).join(",")}]`;
  }
  const entries = Object.entries(value as Record<string, unknown>)
    .filter(([, v]) => v !== undefined)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return `{${entries
    .map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`)
    .join(",")}}`;
}

function bodyHash(body: unknown): string {
  return createHash("sha256").update(canonicalJson(body)).digest("hex");
}

interface ReviewParams {
  id: string;
}

/** Role guard (parent §5.2/§11.1): review actions require reviewer or
 *  pi_admin. Runs after the global session+CSRF hook (auth.ts). */
async function requireReviewRole(
  req: FastifyRequest,
  reply: FastifyReply,
): Promise<void> {
  const roles = req.actor?.roles ?? [];
  if (!roles.some((r) => (REVIEW_ROLES as readonly string[]).includes(r))) {
    await sendProblem(reply, {
      status: 403,
      code: "REVIEW_ROLE_REQUIRED",
      title: "Forbidden",
      detail: "Review actions require the reviewer or pi_admin role (parent 5.2/11.1)",
      instance: req.url,
    });
  }
}

export function registerReviewActionRoutes(
  app: FastifyInstance,
  store: CandidateSource,
  journal: ReviewJournal,
): void {
  app.post<{ Params: ReviewParams }>(
    "/api/v1/candidates/:id/review-actions",
    { preHandler: requireReviewRole },
    async (req: FastifyRequest<{ Params: ReviewParams }>, reply: FastifyReply) => {
      const url = req.url;
      const actor = req.actor;
      const actorSubject = actor?.subject ?? "dev:anonymous";

      // -- 1. required headers ----------------------------------------
      const ifMatchRaw = req.headers["if-match"];
      if (typeof ifMatchRaw !== "string" || ifMatchRaw.trim() === "") {
        return sendProblem(reply, {
          status: 400,
          code: "MISSING_IF_MATCH",
          detail: "If-Match header is required (quoted entity version)",
          instance: url,
        });
      }
      const etagMatch = ETAG_RE.exec(ifMatchRaw.trim());
      if (etagMatch === null) {
        return sendProblem(reply, {
          status: 400,
          code: "MALFORMED_IF_MATCH",
          detail: 'If-Match must be a quoted integer ETag, e.g. "3"',
          instance: url,
        });
      }
      const ifMatchVersion = Number.parseInt(etagMatch[1] as string, 10);

      const idemRaw = req.headers["idempotency-key"];
      if (typeof idemRaw !== "string" || idemRaw.trim() === "") {
        return sendProblem(reply, {
          status: 400,
          code: "MISSING_IDEMPOTENCY_KEY",
          detail: "Idempotency-Key header is required (UUID)",
          instance: url,
        });
      }
      const idempotencyKey = idemRaw.trim();
      if (!UUID_RE.test(idempotencyKey)) {
        return sendProblem(reply, {
          status: 400,
          code: "INVALID_IDEMPOTENCY_KEY",
          detail: "Idempotency-Key must be a UUID",
          instance: url,
        });
      }

      // -- 2. body shape ------------------------------------------------
      const shape = reviewActionBodySchema.safeParse(req.body);
      if (!shape.success) {
        return sendProblem(reply, {
          status: 422,
          code: "INVALID_BODY",
          detail: JSON.stringify(shape.error.issues),
          instance: url,
        });
      }
      const body = shape.data;

      // -- 3. action enum membership ------------------------------------
      const action = body.action;
      const phase1Supported = (PHASE1_SUPPORTED_ACTIONS as readonly string[]).includes(
        action,
      );
      const parentDefined = (REVIEW_ACTIONS as readonly string[]).includes(action);
      if (!phase1Supported && parentDefined) {
        // Phase 1 spec section 5: RECLASSIFY / REQUEST_FOLLOWUP are
        // rejected with 422 PHASE1_UNSUPPORTED_ACTION.
        return sendProblem(reply, {
          status: 422,
          code: "PHASE1_UNSUPPORTED_ACTION",
          detail: `'${action}' is defined by the parent contract but not by Phase 1`,
          instance: url,
        });
      }
      if (!phase1Supported) {
        return sendProblem(reply, {
          status: 400,
          code: "INVALID_ACTION",
          detail: "action must be CONFIRM_UNIDENTIFIED or REJECT",
          instance: url,
        });
      }

      // -- 4. rationale presence + length --------------------------------
      const rationale = body.rationale;
      if (typeof rationale !== "string" || rationale.trim() === "") {
        return sendProblem(reply, {
          status: 400,
          code: "MISSING_RATIONALE",
          detail: "rationale is required and must be non-empty",
          instance: url,
        });
      }
      if (rationale.length < RATIONALE_MIN || rationale.length > RATIONALE_MAX) {
        return sendProblem(reply, {
          status: 422,
          code: "RATIONALE_LENGTH",
          detail: `rationale must be between ${RATIONALE_MIN} and ${RATIONALE_MAX} characters`,
          instance: url,
        });
      }

      // -- 5. candidate exists -------------------------------------------
      const rec = store.get(req.params.id);
      if (rec === undefined) {
        return sendProblem(reply, {
          status: 404,
          code: "CANDIDATE_NOT_FOUND",
          detail: `no candidate with id '${req.params.id}'`,
          instance: url,
        });
      }

      // -- 6. idempotency replay / conflict ------------------------------
      // Idempotency routes through the injected ReviewJournal (Approach A):
      // mockReviewJournal wraps the store's in-memory Map (identical
      // behavior), jsonlReviewJournal scans the durable journal. Scope is
      // unchanged: (actor subject, Idempotency-Key).
      const cached = journal.findByIdemKey(actorSubject, idempotencyKey);
      const hash = bodyHash(body);
      if (cached !== undefined) {
        if (cached.bodyHash !== hash) {
          return sendProblem(reply, {
            status: 409,
            code: "IDEMPOTENCY_CONFLICT",
            detail:
              "Idempotency-Key was already used with a different request body",
            instance: url,
          });
        }
        // Replay: same actor + key + body -> the cached response verbatim.
        for (const [name, value] of Object.entries(cached.headers)) {
          reply.header(name, value);
        }
        return reply.status(cached.statusCode).send(cached.payload);
      }

      // -- 6.5 parent section 5.3 body fields, when present, must match
      //         current state. Placed AFTER the idempotency replay (a
      //         retry of a committed action must replay, not re-validate)
      //         and BEFORE the transition check (a stale version is a
      //         concurrency conflict that surfaces first).
      if (
        body.entity_version !== undefined &&
        body.entity_version !== rec.review.entity_version
      ) {
        return sendProblem(reply, {
          status: 409,
          code: "STALE_VERSION",
          detail: `body entity_version ${body.entity_version} does not match current entity_version ${rec.review.entity_version}`,
          instance: url,
          extra: {
            current_version: rec.review.entity_version,
            current_state: rec.status,
            current_evidence_hash: rec.evidence.evidence_hash,
            etag: `"${rec.review.entity_version}"`,
            candidate: rec,
          },
        });
      }
      if (
        body.evidence_hash !== undefined &&
        body.evidence_hash !== rec.evidence.evidence_hash
      ) {
        return sendProblem(reply, {
          status: 409,
          code: "STALE_EVIDENCE",
          detail: "body evidence_hash does not match the current evidence hash",
          instance: url,
          extra: {
            current_version: rec.review.entity_version,
            current_state: rec.status,
            current_evidence_hash: rec.evidence.evidence_hash,
            etag: `"${rec.review.entity_version}"`,
            candidate: rec,
          },
        });
      }

      // -- 7. If-Match vs current entity_version (task R2) ---------------
      const currentVersion = rec.review.entity_version;
      if (ifMatchVersion !== currentVersion) {
        return sendProblem(reply, {
          status: 409,
          code: "STALE_VERSION",
          detail: `If-Match "${ifMatchVersion}" does not match current entity_version ${currentVersion}`,
          instance: url,
          extra: {
            current_version: currentVersion,
            current_state: rec.status,
            current_evidence_hash: rec.evidence.evidence_hash,
            etag: `"${currentVersion}"`,
            candidate: rec,
          },
        });
      }

      // -- 8. state transition legality (task R5) ------------------------
      if (rec.status !== "PENDING_REVIEW") {
        return sendProblem(reply, {
          status: 409,
          code: "INVALID_TRANSITION",
          detail: `candidate is ${rec.status}; only PENDING_REVIEW accepts review actions`,
          instance: url,
          extra: {
            current_state: rec.status,
            etag: `"${currentVersion}"`,
            candidate: rec,
          },
        });
      }

      // -- 9. commit ------------------------------------------------------
      const committed = store.applyReviewAction(rec.candidate_id, action, actorSubject);
      if (!committed.ok) {
        // Unreachable given step 8, but never silently succeed.
        return sendProblem(reply, {
          status: 409,
          code: "INVALID_TRANSITION",
          detail: committed.reason,
          instance: url,
        });
      }
      const newVersion = committed.candidate.review.entity_version;
      const payload = {
        candidate: committed.candidate,
        new_etag: `"${newVersion}"`,
        audit_event_id: committed.audit_event_id,
        action_id: committed.action_id,
        candidate_id: committed.candidate.candidate_id,
        state: committed.candidate.status,
        entity_version: newVersion,
        evidence_hash: committed.candidate.evidence.evidence_hash,
      };
      const headers = {
        etag: `"${newVersion}"`,
        "cache-control": "no-store",
      };
      journal.append({
        actor: actorSubject,
        key: idempotencyKey,
        bodyHash: hash,
        statusCode: 201,
        payload,
        headers,
        candidate_id: committed.candidate.candidate_id,
        action,
        at: new Date().toISOString(),
      });
      for (const [name, value] of Object.entries(headers)) {
        reply.header(name, value);
      }
      return reply.status(201).send(payload);
    },
  );
}
