/**
 * ReviewJournal implementations (task Approach A, PHASE2_WEB_WIRING_SCOPE.md).
 *
 * The review-action route's idempotency lookup + durable append go through a
 * ReviewJournal instead of touching the store's Map directly. The CONTRACT
 * is unchanged - only the write target differs:
 *
 *   mockReviewJournal  wraps a store's in-memory idempotency Map. This is
 *                      today's exact behavior (the route used to call
 *                      store.idempotency.get/set itself), so the mock
 *                      default is byte-identical and the 52 bff tests stay
 *                      green.
 *   jsonlReviewJournal appends an immutable JSONL line per committed action
 *                      and answers idempotency by scanning for a matching
 *                      (actor, key) line - the durable review write path.
 */
import { appendFileSync, existsSync, readFileSync } from "node:fs";
import type { IdempotencyEntry } from "../mock/store";
import type { CandidateSource, JournalEntry, ReviewJournal } from "./types";

/** In-memory journal: wraps a store's idempotency Map (mock default). */
export function mockReviewJournal(store: CandidateSource): ReviewJournal {
  return {
    findByIdemKey(actor: string, key: string): IdempotencyEntry | undefined {
      return store.idempotency.get(`${actor}|${key}`);
    },
    append(entry: JournalEntry): void {
      store.idempotency.set(`${entry.actor}|${entry.key}`, entry);
    },
  };
}

/**
 * Append-only JSONL journal on disk. One JSON object per line; a committed
 * review action is appended at commit time. Idempotency is answered by
 * scanning for a line whose (actor, key) matches - the same scope the
 * in-memory Map uses ("<actor>|<key>"). An absent file is an empty journal
 * (not an error); an unparsable line is skipped, never fatal to a lookup.
 */
export function jsonlReviewJournal(path: string): ReviewJournal {
  return {
    findByIdemKey(actor: string, key: string): IdempotencyEntry | undefined {
      if (!existsSync(path)) return undefined;
      for (const line of readFileSync(path, "utf8").split("\n")) {
        const trimmed = line.trim();
        if (trimmed === "") continue;
        let entry: JournalEntry;
        try {
          entry = JSON.parse(trimmed) as JournalEntry;
        } catch {
          continue; // skip an unparsable line; keep scanning
        }
        if (entry && entry.actor === actor && entry.key === key) {
          return {
            bodyHash: entry.bodyHash,
            statusCode: entry.statusCode,
            payload: entry.payload,
            headers: entry.headers,
          };
        }
      }
      return undefined;
    },
    append(entry: JournalEntry): void {
      appendFileSync(path, `${JSON.stringify(entry)}\n`, "utf8");
    },
  };
}