/**
 * Auth tests (Phase 2 Option C; PHASE2_OIDC_SCOPE.md D5/D6).
 *
 * Dev-mode session model: dev-login mints a session (cookie + CSRF);
 * /api/v1/auth/session returns subject/roles/csrf; logout clears it. The
 * Phase 1 per-request X-Dev-User stub is GONE: the header is ignored in
 * both modes (D1) and the actor comes only from the session. The OIDC
 * Authorization Code + PKCE flow is covered in oidc.test.ts.
 *
 * fastify.inject() only - no HTTP listener, no network (task R13).
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";
import { devSession } from "./helpers/session";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));
const REASONABLE =
  "Visually inspected the difference cutout; clean residual, no catalog counterpart.";

let app: FastifyInstance;

beforeEach(async () => {
  app = await buildApp({ mockDir: MOCK_DIR });
});

afterEach(async () => {
  await app.close();
});

describe("dev-mode auth (session model)", () => {
  it("dev-login mints a session: HttpOnly SameSite=Lax cookie + subject + roles + csrf_token", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/auth/dev-login",
      headers: { "content-type": "application/json" },
      payload: JSON.stringify({}),
    });
    expect(res.statusCode).toBe(200);
    const setCookie = res.headers["set-cookie"];
    const raw = Array.isArray(setCookie) ? setCookie[0] : setCookie;
    expect(raw).toContain("astra_session=");
    expect(raw).toContain("HttpOnly");
    expect(raw).toContain("SameSite=Lax");
    expect(raw).toContain("Path=/");
    const body = res.json();
    expect(body.subject).toBe("dev:dev-reviewer");
    expect(body.roles).toEqual(["reviewer"]);
    expect(body.csrf_token).toMatch(/^[A-Za-z0-9_-]{40,}$/);
    expect(body.expires_at).toMatch(/Z$/);
  });

  it("dev-login honours {user, role}", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/auth/dev-login",
      headers: { "content-type": "application/json" },
      payload: JSON.stringify({ user: "pi", role: "pi_admin" }),
    });
    expect(res.statusCode).toBe(200);
    expect(res.json().subject).toBe("dev:pi");
    expect(res.json().roles).toEqual(["pi_admin"]);
  });

  it("GET /api/v1/auth/session returns subject/roles/csrf with a session; 401 without", async () => {
    const sess = await devSession(app);
    const ok = await app.inject({
      method: "GET",
      url: "/api/v1/auth/session",
      headers: { cookie: sess.cookie },
    });
    expect(ok.statusCode).toBe(200);
    expect(ok.json()).toMatchObject({
      subject: "dev:dev-reviewer",
      roles: ["reviewer"],
      csrf_token: sess.csrfToken,
    });

    const anon = await app.inject({ method: "GET", url: "/api/v1/auth/session" });
    expect(anon.statusCode).toBe(401);
    expect(anon.json().code).toBe("UNAUTHENTICATED");
  });

  it("X-Dev-User is ignored: the actor comes only from the session (D1)", async () => {
    const bob = await devSession(app, { user: "bob" });
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/session",
      headers: { cookie: bob.cookie, "x-dev-user": "alice" },
    });
    expect(res.statusCode).toBe(200);
    expect(res.json().actor.subject).toBe("dev:bob"); // header ignored, not alice
  });

  it("records the session actor in the review-action audit trail", async () => {
    const bob = await devSession(app, { user: "bob" });
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie: bob.cookie,
        "x-csrf-token": bob.csrfToken,
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(res.statusCode).toBe(201);
    expect(res.json().candidate.review.last_action.actor).toBe("dev:bob");
  });

  it("logout clears the session (subsequent session call 401s)", async () => {
    const sess = await devSession(app);
    const out = await app.inject({
      method: "POST",
      url: "/api/v1/auth/logout",
      headers: { cookie: sess.cookie, "x-csrf-token": sess.csrfToken },
    });
    expect(out.statusCode).toBe(204);
    const after = await app.inject({
      method: "GET",
      url: "/api/v1/auth/session",
      headers: { cookie: sess.cookie },
    });
    expect(after.statusCode).toBe(401);
  });

  it("logout requires CSRF (403 without the token)", async () => {
    const sess = await devSession(app);
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/auth/logout",
      headers: { cookie: sess.cookie },
    });
    expect(res.statusCode).toBe(403);
    expect(res.json().code).toBe("CSRF_TOKEN_MISSING_OR_MISMATCH");
  });

  it("dev mode is refused when NODE_ENV=production (D1/D6)", async () => {
    await expect(
      buildApp({ mockDir: MOCK_DIR, authMode: "dev", nodeEnv: "production" }),
    ).rejects.toThrow(/refused when NODE_ENV=production/);
  });
});

describe("oidc-mode auth surface", () => {
  const oidcOpts = {
    authMode: "oidc" as const,
    oidcIssuer: "https://idp.example.test",
    oidcClientId: "astra-bff",
    oidcRedirectUri: "http://localhost:4000/api/v1/auth/callback",
  };

  it("dev-login is 404 in oidc mode (never usable as a bypass)", async () => {
    const oidcApp = await buildApp({ mockDir: MOCK_DIR, ...oidcOpts });
    try {
      const res = await oidcApp.inject({
        method: "POST",
        url: "/api/v1/auth/dev-login",
        headers: { "content-type": "application/json" },
        payload: JSON.stringify({}),
      });
      expect(res.statusCode).toBe(404);
      expect(res.json().code).toBe("DEV_LOGIN_UNAVAILABLE");
    } finally {
      await oidcApp.close();
    }
  });

  it("candidates require a session in oidc mode (401 without one)", async () => {
    const oidcApp = await buildApp({ mockDir: MOCK_DIR, ...oidcOpts });
    try {
      const res = await oidcApp.inject({ method: "GET", url: "/api/v1/candidates" });
      expect(res.statusCode).toBe(401);
      expect(res.json().code).toBe("UNAUTHENTICATED");
    } finally {
      await oidcApp.close();
    }
  });
});