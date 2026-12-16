/**
 * In-memory mock store (task R4/R5).
 *
 * Loads the mock JSON at construction time (fresh per buildApp -> test
 * isolation), validates every candidate record against the zod schema so
 * a malformed fixture fails loudly, and holds the mutable review state:
 * entity_version, status transitions, audit cursor and the idempotency
 * map. No persistence, no network (task R13).
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { randomUUID } from "node:crypto";
import { candidateSchema } from "../schemas/candidate";
import type {
  CandidateRecord,
  CatalogMatchRow,
  CrossmatchResultBlock,
  LightCurvePoint,
} from "../types";

export interface IdempotencyEntry {
  /** sha256 of the canonically-serialized request body (task R3). */
  bodyHash: string;
  statusCode: number;
  payload: unknown;
  headers: Record<string, string>;
}

export type ReviewCommit = {
  ok: true;
  candidate: CandidateRecord;
  action_id: string;
  audit_event_id: string;
};

export type ReviewRejection = {
  ok: false;
  reason: "INVALID_TRANSITION";
  candidate: CandidateRecord;
};

export class MockStore {
  readonly mockDir: string;
  /** Insertion order of candidate_id (stable listing order). */
  readonly order: string[] = [];
  readonly matches = new Map<string, CatalogMatchRow[]>();
  readonly lightcurves = new Map<string, LightCurvePoint[]>();
  readonly crossmatchResults = new Map<string, CrossmatchResultBlock>();
  /** key: "<actor subject>|<idempotency key>" (task R3). */
  readonly idempotency = new Map<string, IdempotencyEntry>();
  private readonly byId = new Map<string, CandidateRecord>();

  constructor(mockDir: string) {
    this.mockDir = mockDir;
    const raw = JSON.parse(
      readFileSync(join(mockDir, "candidates.json"), "utf8"),
    ) as unknown;
    if (!Array.isArray(raw)) {
      throw new Error("candidates.json must contain a JSON array of records");
    }
    for (const item of raw) {
      const parsed = candidateSchema.safeParse(item);
      if (!parsed.success) {
        const where = (item as { candidate_id?: unknown })?.candidate_id;
        throw new Error(
          `mock candidate record failed schema validation ` +
            `(candidate_id=${JSON.stringify(where)}): ` +
            JSON.stringify(parsed.error.issues.slice(0, 5)),
        );
      }
      const rec: CandidateRecord = parsed.data;
      if (this.byId.has(rec.candidate_id)) {
        throw new Error(`duplicate candidate_id in mock data: ${rec.candidate_id}`);
      }
      this.order.push(rec.candidate_id);
      this.byId.set(rec.candidate_id, rec);
    }
    for (const id of this.order) {
      this.matches.set(
        id,
        JSON.parse(
          readFileSync(join(mockDir, "catalog_matches", `${id}.json`), "utf8"),
        ) as CatalogMatchRow[],
      );
      this.lightcurves.set(
        id,
        JSON.parse(
          readFileSync(join(mockDir, "lightcurves", `${id}.json`), "utf8"),
        ) as LightCurvePoint[],
      );
      this.crossmatchResults.set(
        id,
        JSON.parse(
          readFileSync(join(mockDir, "crossmatch", `${id}.json`), "utf8"),
        ) as CrossmatchResultBlock,
      );
    }
  }

  get(id: string): CandidateRecord | undefined {
    return this.byId.get(id);
  }

  listAll(): CandidateRecord[] {
    return this.order.map((id) => this.byId.get(id) as CandidateRecord);
  }

  /**
   * Task R5 state transitions:
   *   PENDING_REVIEW --CONFIRM_UNIDENTIFIED--> CONFIRMED_UNIDENTIFIED
   *   PENDING_REVIEW --REJECT--> REJECTED
   * Any other starting state is an invalid transition (409 upstream).
   * Mutates the in-memory record; subsequent GETs reflect the new status.
   */
  applyReviewAction(
    id: string,
    action: string,
    actorSubject: string,
  ): ReviewCommit | ReviewRejection {
    const rec = this.byId.get(id);
    if (!rec) throw new Error(`applyReviewAction: unknown candidate ${id}`);
    if (rec.status !== "PENDING_REVIEW") {
      return { ok: false, reason: "INVALID_TRANSITION", candidate: rec };
    }
    const actionId = randomUUID();
    const auditEventId = randomUUID();
    const now = new Date().toISOString();
    rec.status =
      action === "CONFIRM_UNIDENTIFIED" ? "CONFIRMED_UNIDENTIFIED" : "REJECTED";
    rec.review.entity_version += 1;
    rec.review.last_action = {
      action,
      actor: actorSubject,
      at: now,
      audit_event_id: auditEventId,
    };
    rec.review.audit_cursor = nextAuditCursor(rec.review.audit_cursor);
    rec.updated_at = now;
    return { ok: true, candidate: rec, action_id: actionId, audit_event_id: auditEventId };
  }

  static etagOf(rec: CandidateRecord): string {
    return `"${rec.review.entity_version}"`;
  }
}

/** "audit:0000000000048129" -> "audit:0000000000048130" (monotonic). */
export function nextAuditCursor(cursor: string): string {
  const match = /^audit:(\d+)$/.exec(cursor);
  if (!match) return cursor; // leave unexpected shapes untouched
  const next = BigInt(match[1] as string) + 1n;
  return `audit:${next.toString().padStart(16, "0")}`;
}
