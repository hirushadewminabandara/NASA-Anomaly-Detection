/**
 * Approach A reviewJournal tests (PHASE2_WEB_WIRING_SCOPE.md D4).
 *
 * Two layers:
 *  - unit: jsonlReviewJournal append / findByIdemKey round-trip + scoping.
 *  - route: the review-action contract is UNCHANGED when a JSONL journal is
 *    the write target - 201 + persisted line + state visible, idempotent
 *    replay (one line), same-key/different-body conflict, stale If-Match,
 *    missing rationale. These mirror reviewActions.test.ts but with
 *    REVIEW_JOURNAL_PATH active, proving the write target changed, not the
 *    contract.
 */
import { randomUUID } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";
import { jsonlReviewJournal } from "../src/sources/reviewJournal";
import { devSession, type DevSession } from "./helpers/session";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));
const REASONABLE =
  "Visually inspected the difference cutout; clean residual, no catalog counterpart.";

let app: FastifyInstance | undefined;
let sess: DevSession;
let tmp: string;
let journalPath: string;

beforeEach(() => {
  tmp = mkdtempSync(join(tmpdir(), "astra-journal-"));
  journalPath = join(tmp, "reviews.jsonl");
});

afterEach(async () => {
  if (app) {
    await app.close();
    app = undefined;
  }
});

function post(id: string, body: unknown, headers: Record<string, string> = {}) {
  return app!.inject({
    method: "POST",
    url: `/api/v1/candidates/${id}/review-actions`,
    headers: {
      "content-type": "application/json",
      cookie: sess.cookie,
      "x-csrf-token": sess.csrfToken,
      ...headers,
    },
    payload: typeof body === "string" ? body : JSON.stringify(body),
  });
}

function okHeaders(version: number): Record<string, string> {
  return { "if-match": `"${version}"`, "idempotency-key": randomUUID() };
}

function journalLines(): unknown[] {
  // An untouched journal (nothing ever committed) correctly has no file at
  // all - the JSONL journal is created lazily by the first append. Absent
  // file == zero lines.
  if (!existsSync(journalPath)) return [];
  return readFileSync(journalPath, "utf8")
    .split("\n")
    .filter((l) => l.trim() !== "")
    .map((l) => JSON.parse(l));
}

describe("jsonlReviewJournal (unit)", () => {
  it("append writes one JSONL line; findByIdemKey reads it back, scoped per actor", () => {
    const j = jsonlReviewJournal(journalPath);
    j.append({
      actor: "dev:alice",
      key: "k1",
      bodyHash: "h1",
      statusCode: 201,
      payload: { ok: 1 },
      headers: { etag: '"2"' },
      candidate_id: "candidate_2",
      action: "REJECT",
      at: "2026-12-19T00:00:00.000Z",
    });
    expect(existsSync(journalPath)).toBe(true);
    expect(journalLines()).toHaveLength(1);

    const found = j.findByIdemKey("dev:alice", "k1");
    expect(found).toMatchObject({ bodyHash: "h1", statusCode: 201 });
    // Scoped by (actor, key): neither a different key nor a different actor
    // resolves to this entry.
    expect(j.findByIdemKey("dev:alice", "nope")).toBeUndefined();
    expect(j.findByIdemKey("dev:bob", "k1")).toBeUndefined();
  });

  it("an absent journal file is an empty journal, not an error", () => {
    const j = jsonlReviewJournal(join(tmp, "missing.jsonl"));
    expect(j.findByIdemKey("a", "b")).toBeUndefined();
  });
});

describe("review-action contract with a JSONL journal active (route round-trip)", () => {
  it("commits 201, persists exactly one journal line, state visible on GET", async () => {
    app = await buildApp({ mockDir: MOCK_DIR, reviewJournalPath: journalPath });
    sess = await devSession(app);

    const res = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      okHeaders(1),
    );
    expect(res.statusCode).toBe(201);

    const lines = journalLines();
    expect(lines).toHaveLength(1);
    expect(lines[0]).toMatchObject({
      candidate_id: "candidate_2",
      action: "CONFIRM_UNIDENTIFIED",
      statusCode: 201,
    });

    const detail = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    expect(detail.json().candidate.status).toBe("CONFIRMED_UNIDENTIFIED");
  });

  it("idempotent replay: same (actor, key, body) returns the same 201 and writes no new line", async () => {
    app = await buildApp({ mockDir: MOCK_DIR, reviewJournalPath: journalPath });
    sess = await devSession(app);

    const key = randomUUID();
    const body = { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE };
    const headers = { "if-match": '"1"', "idempotency-key": key };

    const first = await post("candidate_2", body, headers);
    const replay = await post("candidate_2", body, headers);
    expect(first.statusCode).toBe(201);
    expect(replay.statusCode).toBe(201);
    expect(replay.json()).toEqual(first.json());
    expect(journalLines()).toHaveLength(1); // replay does not re-append
  });

  it("same key + different body -> 409 IDEMPOTENCY_CONFLICT", async () => {
    app = await buildApp({ mockDir: MOCK_DIR, reviewJournalPath: journalPath });
    sess = await devSession(app);

    const key = randomUUID();
    const headers = { "if-match": '"1"', "idempotency-key": key };
    const first = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      headers,
    );
    expect(first.statusCode).toBe(201);

    const conflict = await post(
      "candidate_2",
      { action: "REJECT", rationale: "A different rationale entirely." },
      headers,
    );
    expect(conflict.statusCode).toBe(409);
    expect(conflict.json().code).toBe("IDEMPOTENCY_CONFLICT");
  });

  it("stale If-Match -> 409 STALE_VERSION carrying the current version", async () => {
    app = await buildApp({ mockDir: MOCK_DIR, reviewJournalPath: journalPath });
    sess = await devSession(app);

    const res = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      okHeaders(99),
    );
    expect(res.statusCode).toBe(409);
    expect(res.json().code).toBe("STALE_VERSION");
    expect(res.json().current_version).toBe(1);
    expect(journalLines()).toHaveLength(0); // nothing committed
  });

  it("missing rationale -> 400 MISSING_RATIONALE (journal untouched)", async () => {
    app = await buildApp({ mockDir: MOCK_DIR, reviewJournalPath: journalPath });
    sess = await devSession(app);

    const res = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED" },
      okHeaders(1),
    );
    expect(res.statusCode).toBe(400);
    expect(res.json().code).toBe("MISSING_RATIONALE");
    expect(journalLines()).toHaveLength(0);
  });
});