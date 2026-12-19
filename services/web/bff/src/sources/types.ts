/**
 * Approach A data-plane seams (PHASE2_WEB_WIRING_SCOPE.md).
 *
 * CandidateSource is the surface the candidate list/detail + cutout routes
 * read from, and the review route mutates. MockStore (mock/store.ts) already
 * exposes exactly this shape, so it satisfies CandidateSource structurally
 * and the mock default is unchanged by construction. FileCandidateStore
 * (fileSource.ts) implements the same interface over a single JSON file.
 *
 * ReviewJournal is the review WRITE target: the route's idempotency lookup
 * plus its durable append. The review-action CONTRACT (If-Match,
 * Idempotency-Key, 409/400/422 semantics, the 9-step validation order) lives
 * in routes/reviewActions.ts and is NOT changed here - only the target the
 * route writes idempotency to is injected.
 */
import type {
  CandidateRecord,
  CatalogMatchRow,
  LightCurvePoint,
  CrossmatchResultBlock,
} from "../types";
import type {
  IdempotencyEntry,
  ReviewCommit,
  ReviewRejection,
} from "../mock/store";

export type { IdempotencyEntry, ReviewCommit, ReviewRejection };

/**
 * Candidate read + review-mutation surface = MockStore's public shape. This
 * is the task's "CandidateSource (list, get)" plus the detail-route accessors
 * (matches / lightcurves / crossmatchResults) and the review mutation
 * (applyReviewAction) the routes already call on the store, so widening the
 * route signatures from MockStore to this interface changes no route body.
 */
export interface CandidateSource {
  get(id: string): CandidateRecord | undefined;
  listAll(): CandidateRecord[];
  readonly matches: Map<string, CatalogMatchRow[]>;
  readonly lightcurves: Map<string, LightCurvePoint[]>;
  readonly crossmatchResults: Map<string, CrossmatchResultBlock>;
  readonly idempotency: Map<string, IdempotencyEntry>;
  applyReviewAction(
    id: string,
    action: string,
    actor: string,
  ): ReviewCommit | ReviewRejection;
}

/** One persisted review-action journal line (idempotency + audit record). */
export interface JournalEntry extends IdempotencyEntry {
  actor: string;
  key: string;
  candidate_id: string;
  action: string;
  at: string;
}

/** Review write target: idempotency lookup by (actor, key) + append. */
export interface ReviewJournal {
  findByIdemKey(actor: string, key: string): IdempotencyEntry | undefined;
  append(entry: JournalEntry): void;
}