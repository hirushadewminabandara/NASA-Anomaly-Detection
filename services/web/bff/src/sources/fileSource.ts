/**
 * fileSource: a CandidateSource backed by a single JSON file - the
 * integration harness output (e.g. out/candidate_integrated.json produced by
 * scripts/build_candidate_json.mjs).
 *
 * The file holds an array of section-4.5 candidate records (or a single
 * record). Every record is validated through the SAME zod schema the mock
 * store uses (schemas/candidate.ts), so a malformed record fails loudly at
 * startup with the failing fields named - never a silent empty list (E2
 * discipline; task: "Missing/malformed file -> explicit error").
 *
 * The integration output carries candidate records only. The per-candidate
 * catalog-match / lightcurve / crossmatch companion datasets are mock
 * fixtures, so matches / lightcurves / crossmatchResults serve empty here.
 *
 * Review mutation + idempotency behave exactly as the mock store's: the
 * record is held in memory for the session (a committed decision is visible
 * on subsequent GETs), and the DURABLE record of decisions is the
 * ReviewJournal (reviewJournal.ts), not this read-only input file.
 */
import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { candidateSchema } from "../schemas/candidate";
import {
  nextAuditCursor,
  type IdempotencyEntry,
  type ReviewCommit,
  type ReviewRejection,
} from "../mock/store";
import type {
  CandidateRecord,
  CatalogMatchRow,
  LightCurvePoint,
  CrossmatchResultBlock,
} from "../types";
import type { CandidateSource } from "./types";

export class FileCandidateStore implements CandidateSource {
  readonly filePath: string;
  /** Insertion order of candidate_id (stable listing order). */
  readonly order: string[] = [];
  readonly matches = new Map<string, CatalogMatchRow[]>();
  readonly lightcurves = new Map<string, LightCurvePoint[]>();
  readonly crossmatchResults = new Map<string, CrossmatchResultBlock>();
  /** key: "<actor subject>|<idempotency key>" (same scheme as MockStore). */
  readonly idempotency = new Map<string, IdempotencyEntry>();
  private readonly byId = new Map<string, CandidateRecord>();

  constructor(filePath: string) {
    this.filePath = filePath;
    let raw: unknown;
    try {
      raw = JSON.parse(readFileSync(filePath, "utf8"));
    } catch (exc) {
      throw new Error(
        `CANDIDATE_FILE_PATH could not be read or parsed (${filePath}): ` +
          `${(exc as Error).message}`,
      );
    }
    const items: unknown[] = Array.isArray(raw) ? raw : [raw];
    for (const item of items) {
      const parsed = candidateSchema.safeParse(item);
      if (!parsed.success) {
        const where = (item as { candidate_id?: unknown })?.candidate_id;
        throw new Error(
          `candidate file record failed schema validation ` +
            `(candidate_id=${JSON.stringify(where)}): ` +
            JSON.stringify(parsed.error.issues.slice(0, 5)),
        );
      }
      const rec: CandidateRecord = parsed.data;
      if (this.byId.has(rec.candidate_id)) {
        throw new Error(
          `duplicate candidate_id in candidate file: ${rec.candidate_id}`,
        );
      }
      this.order.push(rec.candidate_id);
      this.byId.set(rec.candidate_id, rec);
    }
  }

  get(id: string): CandidateRecord | undefined {
    return this.byId.get(id);
  }

  listAll(): CandidateRecord[] {
    return this.order.map((id) => this.byId.get(id) as CandidateRecord);
  }

  /**
   * Task R5 state transitions - identical to MockStore.applyReviewAction:
   *   PENDING_REVIEW --CONFIRM_UNIDENTIFIED--> CONFIRMED_UNIDENTIFIED
   *   PENDING_REVIEW --REJECT--> REJECTED
   * Any other starting state is an invalid transition (409 upstream).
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
}

export function fileSource(filePath: string): CandidateSource {
  return new FileCandidateStore(filePath);
}