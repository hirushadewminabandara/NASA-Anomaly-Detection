/**
 * Candidate list + detail + dev-session routes (task R1/R4/R6/R9).
 *
 * Mirrors parent section 5.2 endpoint shapes:
 *   GET /api/v1/candidates          query: status, sort, after (opaque
 *                                   cursor), limit
 *                                   -> {items, next_cursor, total}
 *   GET /api/v1/candidates/:id      full Candidate record + ETag header;
 *                                   404 when not found
 *   GET /api/v1/session             dev-mode actor echo (task R9)
 *
 * The Phase 1 spec also allows status/match_tier/min_score/from/to/survey
 * filters; all are honoured (unknown query keys are ignored, never guessed
 * into results). Sorting is stable: the requested field, then
 * candidate_id ASC as the tie-breaker.
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { createHash } from "node:crypto";
import type { CandidateSource } from "../sources/types";
import { sendProblem } from "../lib/problem";
import type {
  CandidateDetailResponse,
  CandidateRecord,
  CandidateSummary,
} from "../types";

const SORT_FIELDS = new Set([
  "priority",
  "created_at",
  "anomaly_score",
  "real_probability",
  "candidate_id",
]);

interface ListQuery {
  status?: string;
  sort?: string;
  after?: string;
  limit?: string;
  match_tier?: string;
  min_score?: string;
  from?: string;
  to?: string;
  survey?: string;
}

function summaryOf(rec: CandidateRecord): CandidateSummary {
  return {
    candidate_id: rec.candidate_id,
    internal_designation: rec.internal_designation,
    status: rec.status,
    position: {
      ra_icrs_deg: rec.position.ra_icrs_deg,
      dec_icrs_deg: rec.position.dec_icrs_deg,
    },
    scores: {
      priority: rec.scores.priority,
      anomaly_score: rec.scores.anomaly_score,
      real_probability: rec.scores.real_probability,
    },
    maximum_identity_tier: rec.crossmatch.maximum_identity_tier,
    evidence_state: rec.evidence_state,
    survey: rec.detection_summary.survey,
    created_at: rec.created_at,
    queue_tier: rec.extension.queue_tier,
    entity_version: rec.review.entity_version,
  };
}

/** Opaque cursor: base64url of a JSON blob. Clients must not parse it. */
function encodeCursor(payload: Record<string, unknown>): string {
  return Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
}

function decodeCursor(raw: string): Record<string, unknown> | null {
  try {
    const parsed = JSON.parse(
      Buffer.from(raw, "base64url").toString("utf8"),
    ) as unknown;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

function filterHash(query: ListQuery): string {
  const canonical = JSON.stringify({
    status: query.status ?? null,
    match_tier: query.match_tier ?? null,
    min_score: query.min_score ?? null,
    from: query.from ?? null,
    to: query.to ?? null,
    survey: query.survey ?? null,
    sort: query.sort ?? null,
  });
  return createHash("sha256").update(canonical).digest("hex").slice(0, 16);
}

function matchesFilters(
  rec: CandidateRecord,
  q: ListQuery,
  minScore: number | null,
): boolean {
  if (q.status !== undefined && rec.status !== q.status) return false;
  if (q.survey !== undefined && rec.detection_summary.survey !== q.survey) {
    return false;
  }
  if (
    q.match_tier !== undefined &&
    rec.crossmatch.maximum_identity_tier !== q.match_tier
  ) {
    return false;
  }
  if (minScore !== null && rec.scores.priority < minScore) return false;
  if (q.from !== undefined && rec.created_at < q.from) return false;
  if (q.to !== undefined && rec.created_at > q.to) return false;
  return true;
}

function compareRecords(a: CandidateRecord, b: CandidateRecord, field: string): number {
  let cmp = 0;
  switch (field) {
    case "priority":
      cmp = a.scores.priority - b.scores.priority;
      break;
    case "anomaly_score":
      cmp = a.scores.anomaly_score - b.scores.anomaly_score;
      break;
    case "real_probability":
      cmp = a.scores.real_probability - b.scores.real_probability;
      break;
    case "created_at":
      cmp = a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0;
      break;
    default:
      cmp = 0;
  }
  if (cmp !== 0) return -cmp; // descending by default (priority-first UI)
  // Stable tie-breaker: candidate_id ASC.
  return a.candidate_id < b.candidate_id ? -1 : a.candidate_id > b.candidate_id ? 1 : 0;
}

export function registerCandidateRoutes(
  app: FastifyInstance,
  store: CandidateSource,
): void {
  // ---- dev-mode session echo (task R9) -------------------------------
  app.get("/api/v1/session", async (req, reply) => {
    reply.header("cache-control", "no-store");
    return { actor: req.actor };
  });

  // ---- candidate list (task R1) --------------------------------------
  app.get<{ Querystring: ListQuery }>(
    "/api/v1/candidates",
    async (req, reply) => {
      const q = req.query;
      const url = req.url;

      // limit: default 50, max 200 (Phase 1 cap).
      let limit = 50;
      if (q.limit !== undefined) {
        const parsed = Number.parseInt(q.limit, 10);
        if (!Number.isInteger(parsed) || parsed < 1 || parsed > 200) {
          return sendProblem(reply, {
            status: 400,
            code: "INVALID_LIMIT",
            detail: "limit must be an integer between 1 and 200",
            instance: url,
          });
        }
        limit = parsed;
      }

      const fhash = filterHash(q);

      // Opaque cursor: validates against the same filter hash, else 400.
      let startIndex = 0;
      if (q.after !== undefined && q.after !== "") {
        const cursor = decodeCursor(q.after);
        if (cursor === null) {
          return sendProblem(reply, {
            status: 400,
            code: "INVALID_CURSOR",
            detail: "after is not a valid opaque cursor",
            instance: url,
          });
        }
        if (cursor["filter_hash"] !== fhash) {
          return sendProblem(reply, {
            status: 400,
            code: "CURSOR_FILTER_MISMATCH",
            detail:
              "cursor was issued for a different filter set; drop 'after' when changing filters",
            instance: url,
          });
        }
        const idx = Number(cursor["index"]);
        if (!Number.isInteger(idx) || idx < 0) {
          return sendProblem(reply, {
            status: 400,
            code: "INVALID_CURSOR",
            detail: "cursor index is not a non-negative integer",
            instance: url,
          });
        }
        startIndex = idx;
      }

      // Validate the numeric filter once, before filtering, so an invalid
      // min_score answers a single clean 400 (never a partial result set).
      let minScore: number | null = null;
      if (q.min_score !== undefined) {
        minScore = Number.parseFloat(q.min_score);
        if (!Number.isFinite(minScore)) {
          return sendProblem(reply, {
            status: 400,
            code: "INVALID_QUERY",
            detail: "min_score must be a number",
            instance: url,
          });
        }
      }

      const filtered: CandidateRecord[] = [];
      for (const rec of store.listAll()) {
        if (matchesFilters(rec, q, minScore)) filtered.push(rec);
      }

      // Sort: requested field (default priority DESC), candidate_id ASC.
      const field = SORT_FIELDS.has(q.sort ?? "") ? (q.sort as string) : "priority";
      filtered.sort((a, b) => compareRecords(a, b, field));

      const page = filtered.slice(startIndex, startIndex + limit);
      const nextIndex = startIndex + page.length;
      const nextCursor =
        nextIndex < filtered.length
          ? encodeCursor({ index: nextIndex, filter_hash: fhash })
          : null;

      reply.header("cache-control", "no-store");
      return {
        items: page.map(summaryOf),
        next_cursor: nextCursor,
        total: filtered.length,
      };
    },
  );

  // ---- candidate detail (task R1) ------------------------------------
  app.get<{ Params: { id: string } }>(
    "/api/v1/candidates/:id",
    async (req, reply) => {
      const rec = store.get(req.params.id);
      if (rec === undefined) {
        return sendProblem(reply, {
          status: 404,
          code: "CANDIDATE_NOT_FOUND",
          detail: `no candidate with id '${req.params.id}'`,
          instance: req.url,
        });
      }
      // ETag = quoted entity_version (task R2).
      reply.header("etag", `"${rec.review.entity_version}"`);
      reply.header("cache-control", "no-store");
      const cutoutBase = `/api/v1/candidates/${rec.candidate_id}/cutouts`;
      const detail: CandidateDetailResponse = {
        candidate: rec,
        matches: store.matches.get(rec.candidate_id) ?? [],
        crossmatch_result: store.crossmatchResults.get(rec.candidate_id) ?? null,
        lightcurve: store.lightcurves.get(rec.candidate_id) ?? [],
        cutouts: {
          science: `${cutoutBase}/science`,
          reference: `${cutoutBase}/reference`,
          difference: `${cutoutBase}/difference`,
        },
      };
      return detail;
    },
  );
}
