/**
 * BFF candidate list/detail/cutout route tests (task AC1, R12).
 *
 * fastify.inject() only - no HTTP listener, no network (task R13).
 * Each test gets a fresh app (fresh mock store) so review mutations in
 * one test never leak into another.
 *
 * Phase 2 Option C: every /api/v1/candidates* route now requires a valid
 * session (PHASE2_OIDC_SCOPE.md D5), so each request carries a dev-session
 * cookie. The route assertions themselves are unchanged.
 */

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

describe("GET /api/v1/candidates", () => {
  it("returns the 5 mock candidates with the summary fields (AC1)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates",
      headers: { cookie: sess.cookie },
    });
    expect(res.statusCode).toBe(200);
    const body = res.json();
    expect(body.items).toHaveLength(5);
    expect(body.total).toBe(5);
    expect(body.next_cursor).toBeNull();
    for (const item of body.items) {
      expect(item).toMatchObject({
        internal_designation: expect.any(String),
        status: expect.any(String),
        queue_tier: expect.any(String),
        evidence_state: expect.any(String),
        maximum_identity_tier: expect.any(String),
        survey: "ROMAN_SIMULATED",
        created_at: expect.any(String),
        entity_version: expect.any(Number),
      });
      expect(typeof item.scores.priority).toBe("number");
      expect(typeof item.position.ra_icrs_deg).toBe("number");
      expect(typeof item.position.dec_icrs_deg).toBe("number");
    }
  });

  it("orders by priority DESC with a stable candidate_id tie-breaker", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates",
      headers: { cookie: sess.cookie },
    });
    const ids = res.json().items.map((i: { candidate_id: string }) => i.candidate_id);
    // priorities: c2 0.91, c5 0.45, c3 0.31, c4 0.15, c1 0.12
    expect(ids).toEqual([
      "candidate_2",
      "candidate_5",
      "candidate_3",
      "candidate_4",
      "candidate_1",
    ]);
  });

  it("filters by status=PENDING_REVIEW (AC1)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?status=PENDING_REVIEW",
      headers: { cookie: sess.cookie },
    });
    expect(res.statusCode).toBe(200);
    const body = res.json();
    expect(body.items).toHaveLength(2);
    expect(body.total).toBe(2);
    for (const item of body.items) {
      expect(item.status).toBe("PENDING_REVIEW");
    }
    const ids = body.items.map((i: { candidate_id: string }) => i.candidate_id);
    expect(ids.sort()).toEqual(["candidate_2", "candidate_3"]);
  });

  it("filters by min_score and rejects a non-numeric min_score", async () => {
    const ok = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?min_score=0.3",
      headers: { cookie: sess.cookie },
    });
    expect(ok.statusCode).toBe(200);
    expect(ok.json().items).toHaveLength(3); // c2 0.91, c5 0.45, c3 0.31

    const bad = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?min_score=abc",
      headers: { cookie: sess.cookie },
    });
    expect(bad.statusCode).toBe(400);
    expect(bad.json().code).toBe("INVALID_QUERY");
  });

  it("paginates with an opaque cursor and rejects cursors from other filters", async () => {
    const p1 = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?limit=2",
      headers: { cookie: sess.cookie },
    });
    expect(p1.statusCode).toBe(200);
    const b1 = p1.json();
    expect(b1.items).toHaveLength(2);
    expect(b1.next_cursor).not.toBeNull();
    const c1 = b1.next_cursor;

    // base64url cursors are URL-safe; plain concatenation is correct.
    const p2 = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?limit=2&after=" + c1,
      headers: { cookie: sess.cookie },
    });
    const b2 = p2.json();
    expect(b2.items).toHaveLength(2);
    const ids1 = b1.items.map((i: { candidate_id: string }) => i.candidate_id);
    const ids2 = b2.items.map((i: { candidate_id: string }) => i.candidate_id);
    expect(ids1.filter((id: string) => ids2.includes(id))).toHaveLength(0);
    const c2 = b2.next_cursor;

    const p3 = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?limit=2&after=" + c2,
      headers: { cookie: sess.cookie },
    });
    const b3 = p3.json();
    expect(b3.items).toHaveLength(1);
    expect(b3.next_cursor).toBeNull();

    // A cursor issued without a status filter must not be reused with one.
    const mismatch = await app.inject({
      method: "GET",
      url: "/api/v1/candidates?status=PENDING_REVIEW&after=" + c1,
      headers: { cookie: sess.cookie },
    });
    expect(mismatch.statusCode).toBe(400);
    expect(mismatch.json().code).toBe("CURSOR_FILTER_MISMATCH");
  });

  it("rejects out-of-range limits", async () => {
    for (const limit of ["0", "201", "abc"]) {
      const res = await app.inject({
        method: "GET",
        url: `/api/v1/candidates?limit=${limit}`,
        headers: { cookie: sess.cookie },
      });
      expect(res.statusCode).toBe(400);
      expect(res.json().code).toBe("INVALID_LIMIT");
    }
  });
});

describe("GET /api/v1/candidates/:id", () => {
  it("returns the full candidate with an ETag header and companion datasets (AC1)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    expect(res.statusCode).toBe(200);
    expect(res.headers.etag).toBe('"1"');
    expect(res.headers["cache-control"]).toBe("no-store");

    const body = res.json();
    expect(body.candidate.candidate_id).toBe("candidate_2");
    expect(body.candidate.status).toBe("PENDING_REVIEW");
    // Section 4.5 blocks present on the record:
    expect(body.candidate.schema_version).toBe("astra.candidate.v1");
    expect(body.candidate.position.healpix_nside64).toBeTypeOf("number");
    expect(body.candidate.scores.real_probability).toBe(0.98);
    expect(body.candidate.provenance.run_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,
    );
    expect(body.candidate.evidence.evidence_hash).toMatch(/^[0-9a-f]{64}$/);
    // Phase 1 section 4.2 evidence fields:
    expect(body.candidate.evidence_state).toBe("COMPLETE");
    // Companion datasets:
    expect(body.matches).toHaveLength(6);
    expect(body.lightcurve).toHaveLength(48);
    expect(body.cutouts).toEqual({
      science: "/api/v1/candidates/candidate_2/cutouts/science",
      reference: "/api/v1/candidates/candidate_2/cutouts/reference",
      difference: "/api/v1/candidates/candidate_2/cutouts/difference",
    });
  });

  it("returns a problem+json 404 for an unknown candidate (AC1)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/nonexistent",
      headers: { cookie: sess.cookie },
    });
    expect(res.statusCode).toBe(404);
    expect(res.headers["content-type"]).toContain("application/problem+json");
    expect(res.json().code).toBe("CANDIDATE_NOT_FOUND");
    expect(res.json().trace_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,
    );
  });
});

describe("GET /api/v1/candidates/:id/cutouts/:kind", () => {
  it("serves deterministic SVG cutouts (task R6, AC7)", async () => {
    const a = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2/cutouts/science",
      headers: { cookie: sess.cookie },
    });
    const b = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2/cutouts/science",
      headers: { cookie: sess.cookie },
    });
    expect(a.statusCode).toBe(200);
    expect(a.headers["content-type"]).toContain("text/svg+xml");
    expect(a.body).toContain("<svg");
    expect(a.body).toBe(b.body); // deterministic per (candidate_id, kind)

    // A point-source candidate shows rings; an artifact candidate shows a streak.
    const point = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2/cutouts/science",
      headers: { cookie: sess.cookie },
    });
    const artifact = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_4/cutouts/science",
      headers: { cookie: sess.cookie },
    });
    expect(point.body).toContain("<circle");
    expect(artifact.body).toContain("<line");

    const reference = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2/cutouts/reference",
      headers: { cookie: sess.cookie },
    });
    expect(reference.statusCode).toBe(200);
    expect(reference.body).toContain("<svg");
  });

  it("404s on an unsupported kind and on an unknown candidate", async () => {
    const badKind = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2/cutouts/ultraviolet",
      headers: { cookie: sess.cookie },
    });
    expect(badKind.statusCode).toBe(404);
    expect(badKind.json().code).toBe("CUTOUT_KIND_UNSUPPORTED");

    const badId = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/nonexistent/cutouts/science",
      headers: { cookie: sess.cookie },
    });
    expect(badId.statusCode).toBe(404);
    expect(badId.json().code).toBe("CANDIDATE_NOT_FOUND");
  });
});

describe("session requirement on candidate routes (Phase 2 Option C, D5)", () => {
  it("401s a candidates GET without a session", async () => {
    const res = await app.inject({ method: "GET", url: "/api/v1/candidates" });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("UNAUTHENTICATED");
  });
});