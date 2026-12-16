/**
 * BFF review-action contract tests (task AC1, R2, R3, R5).
 *
 * Covers: 201 + new ETag, 409 stale ETag (with current candidate + ETag),
 * 400 missing rationale, 409 non-PENDING candidate, idempotent replay,
 * idempotency conflict, 422 invalid body / Phase 1-unsupported action,
 * 404, header validation, audit cursor + last_action bookkeeping.
 */

import { randomUUID } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";
import { devSession, type DevSession } from "./helpers/session";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));

let app: FastifyInstance;
let sess: DevSession;

beforeEach(async () => {
  app = await buildApp({ mockDir: MOCK_DIR });
  sess = await devSession(app);
});

afterEach(async () => {
  await app.close();
});

const REASONABLE =
  "Visually inspected the difference cutout; clean residual, no catalog counterpart.";

function post(id: string, body: unknown, headers: Record<string, string> = {}) {
  return app.inject({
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
  return {
    "if-match": `"${version}"`,
    "idempotency-key": randomUUID(),
  };
}

describe("POST /api/v1/candidates/:id/review-actions", () => {
  it("commits CONFIRM_UNIDENTIFIED: 201 + new ETag + state visible on GET (AC1, R5)", async () => {
    const res = await post("candidate_2", {
      action: "CONFIRM_UNIDENTIFIED",
      rationale: REASONABLE,
    }, okHeaders(1));

    expect(res.statusCode).toBe(201);
    const body = res.json();
    // Task R1 fields:
    expect(body.candidate.status).toBe("CONFIRMED_UNIDENTIFIED");
    expect(body.new_etag).toBe('"2"');
    expect(body.audit_event_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,
    );
    // Parent section 5.3 ReviewActionResult fields:
    expect(body.action_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,
    );
    expect(body.candidate_id).toBe("candidate_2");
    expect(body.state).toBe("CONFIRMED_UNIDENTIFIED");
    expect(body.entity_version).toBe(2);
    expect(body.evidence_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(res.headers.etag).toBe('"2"');

    // Bookkeeping: audit cursor advanced, last_action recorded with actor.
    expect(body.candidate.review.audit_cursor).toBe("audit:0000000000008132");
    expect(body.candidate.review.last_action).toMatchObject({
      action: "CONFIRM_UNIDENTIFIED",
      actor: "dev:dev-reviewer",
    });

    // Subsequent GET reflects the new status and ETag (task R5).
    const detail = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    expect(detail.json().candidate.status).toBe("CONFIRMED_UNIDENTIFIED");
    expect(detail.headers.etag).toBe('"2"');
  });

  it("commits REJECT on a PENDING candidate (R5)", async () => {
    const res = await post(
      "candidate_3",
      { action: "REJECT", rationale: REASONABLE },
      okHeaders(1),
    );
    expect(res.statusCode).toBe(201);
    expect(res.json().state).toBe("REJECTED");
    expect(res.json().new_etag).toBe('"2"');
  });

  it("409s with the current ETag and candidate on a stale If-Match (AC1, R2)", async () => {
    const res = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      okHeaders(99), // stale: current is 1
    );
    expect(res.statusCode).toBe(409);
    expect(res.headers["content-type"]).toContain("application/problem+json");
    const body = res.json();
    expect(body.code).toBe("STALE_VERSION");
    expect(body.current_version).toBe(1);
    expect(body.etag).toBe('"1"');
    expect(body.current_state).toBe("PENDING_REVIEW");
    expect(body.current_evidence_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(body.candidate.candidate_id).toBe("candidate_2");
  });

  it("400s when rationale is missing or blank (AC1)", async () => {
    const missing = await post("candidate_2", { action: "CONFIRM_UNIDENTIFIED" }, okHeaders(1));
    expect(missing.statusCode).toBe(400);
    expect(missing.json().code).toBe("MISSING_RATIONALE");

    const blank = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: "   " },
      okHeaders(1),
    );
    expect(blank.statusCode).toBe(400);
    expect(blank.json().code).toBe("MISSING_RATIONALE");
  });

  it("409s with a reason when the candidate is not PENDING_REVIEW (AC1, R4)", async () => {
    const res = await post(
      "candidate_1", // AUTO_CLOSED_KNOWN
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      okHeaders(1),
    );
    expect(res.statusCode).toBe(409);
    const body = res.json();
    expect(body.code).toBe("INVALID_TRANSITION");
    expect(body.current_state).toBe("AUTO_CLOSED_KNOWN");
    expect(body.detail).toContain("AUTO_CLOSED_KNOWN");
    expect(body.etag).toBe('"1"');
  });

  it("replays the cached response for the same (actor, Idempotency-Key, body) (AC1, R3)", async () => {
    const key = randomUUID();
    const body = { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE };
    const headers = { "if-match": '"1"', "idempotency-key": key };

    const first = await post("candidate_2", body, headers);
    expect(first.statusCode).toBe(201);

    const replay = await post("candidate_2", body, headers);
    expect(replay.statusCode).toBe(201);
    expect(replay.json()).toEqual(first.json()); // verbatim cached response
    expect(replay.headers.etag).toBe(first.headers.etag);
  });

  it("409 IDEMPOTENCY_CONFLICT when the same key carries a different body (AC1, R3)", async () => {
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

  it("scopes idempotency per actor: another actor's same key is not a replay (R3)", async () => {
    const key = randomUUID();
    const body = { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE };

    const asDefault = await post("candidate_2", body, {
      "if-match": '"1"',
      "idempotency-key": key,
    });
    expect(asDefault.statusCode).toBe(201);

    // Same key, same body, different actor (alice's own dev session) -> no
    // replay (different scope); the stale If-Match ("1" vs now "2") surfaces
    // instead. (Phase 2 Option C: the actor is the session, not a header.)
    const alice = await devSession(app, { user: "alice" });
    const asAlice = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie: alice.cookie,
        "x-csrf-token": alice.csrfToken,
        "if-match": '"1"',
        "idempotency-key": key,
      },
      payload: JSON.stringify(body),
    });
    expect(asAlice.statusCode).toBe(409);
    expect(asAlice.json().code).toBe("STALE_VERSION");
  });

  it("422s on an invalid body shape and on malformed JSON (AC1, R1)", async () => {
    const wrongTypes = await post(
      "candidate_2",
      { action: 42, rationale: REASONABLE },
      okHeaders(1),
    );
    expect(wrongTypes.statusCode).toBe(422);
    expect(wrongTypes.json().code).toBe("INVALID_BODY");

    const malformed = await post("candidate_2", "{not json", okHeaders(1));
    expect(malformed.statusCode).toBe(422);
    expect(malformed.json().code).toBe("INVALID_BODY");
  });

  it("422s Phase 1-unsupported actions and 400s unknown actions (Phase 1 spec section 5)", async () => {
    for (const action of ["RECLASSIFY", "REQUEST_FOLLOWUP"]) {
      const res = await post(
        "candidate_2",
        { action, rationale: REASONABLE },
        okHeaders(1),
      );
      expect(res.statusCode).toBe(422);
      expect(res.json().code).toBe("PHASE1_UNSUPPORTED_ACTION");
    }
    const unknown = await post(
      "candidate_2",
      { action: "DELETE_EVERYTHING", rationale: REASONABLE },
      okHeaders(1),
    );
    expect(unknown.statusCode).toBe(400);
    expect(unknown.json().code).toBe("INVALID_ACTION");
  });

  it("422s a rationale outside the 10..10000 character bounds (section 5.3)", async () => {
    const short = await post(
      "candidate_2",
      { action: "CONFIRM_UNIDENTIFIED", rationale: "too short" }, // 9 chars
      okHeaders(1),
    );
    expect(short.statusCode).toBe(422);
    expect(short.json().code).toBe("RATIONALE_LENGTH");
  });

  it("400s missing or malformed required headers", async () => {
    const noIfMatch = await post("candidate_2", {
      action: "CONFIRM_UNIDENTIFIED",
      rationale: REASONABLE,
    }, { "idempotency-key": randomUUID() });
    expect(noIfMatch.statusCode).toBe(400);
    expect(noIfMatch.json().code).toBe("MISSING_IF_MATCH");

    const noKey = await post("candidate_2", {
      action: "CONFIRM_UNIDENTIFIED",
      rationale: REASONABLE,
    }, { "if-match": '"1"' });
    expect(noKey.statusCode).toBe(400);
    expect(noKey.json().code).toBe("MISSING_IDEMPOTENCY_KEY");

    const unquoted = await post("candidate_2", {
      action: "CONFIRM_UNIDENTIFIED",
      rationale: REASONABLE,
    }, { "if-match": "1", "idempotency-key": randomUUID() });
    expect(unquoted.statusCode).toBe(400);
    expect(unquoted.json().code).toBe("MALFORMED_IF_MATCH");

    const badKey = await post("candidate_2", {
      action: "CONFIRM_UNIDENTIFIED",
      rationale: REASONABLE,
    }, { "if-match": '"1"', "idempotency-key": "not-a-uuid" });
    expect(badKey.statusCode).toBe(400);
    expect(badKey.json().code).toBe("INVALID_IDEMPOTENCY_KEY");
  });

  it("404s for an unknown candidate", async () => {
    const res = await post(
      "nonexistent",
      { action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE },
      okHeaders(1),
    );
    expect(res.statusCode).toBe(404);
    expect(res.json().code).toBe("CANDIDATE_NOT_FOUND");
  });

  it("accepts the parent section 5.3 body fields when present, and 409s them when stale", async () => {
    const detail = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    const evidenceHash = detail.json().candidate.evidence.evidence_hash;

    // Current entity_version + evidence_hash in the body: accepted.
    const ok = await post(
      "candidate_2",
      {
        action: "CONFIRM_UNIDENTIFIED",
        rationale: REASONABLE,
        entity_version: 1,
        evidence_hash: evidenceHash,
      },
      okHeaders(1),
    );
    expect(ok.statusCode).toBe(201);

    // Stale entity_version in the body: 409 STALE_VERSION.
    const stale = await post(
      "candidate_5",
      {
        action: "CONFIRM_UNIDENTIFIED",
        rationale: REASONABLE,
        entity_version: 99,
      },
      okHeaders(1),
    );
    expect(stale.statusCode).toBe(409);
    expect(stale.json().code).toBe("STALE_VERSION");
  });
});

describe("review-action auth (Phase 2 Option C, D4/D5)", () => {
  it("401s without a session", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("UNAUTHENTICATED");
  });

  it("403s without a CSRF token (session valid)", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie: sess.cookie,
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(res.statusCode).toBe(403);
    expect(res.json().code).toBe("CSRF_TOKEN_MISSING_OR_MISMATCH");
  });

  it("403s a valid session with the wrong role (read_only)", async () => {
    const reader = await devSession(app, { role: "read_only" });
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie: reader.cookie,
        "x-csrf-token": reader.csrfToken,
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(res.statusCode).toBe(403);
    expect(res.json().code).toBe("REVIEW_ROLE_REQUIRED");
  });

  it("201s a reviewer session with CSRF + If-Match + Idempotency-Key (contract regression)", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie: sess.cookie,
        "x-csrf-token": sess.csrfToken,
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(res.statusCode).toBe(201);
    expect(res.json().candidate.review.last_action.actor).toBe("dev:dev-reviewer");
  });
});
