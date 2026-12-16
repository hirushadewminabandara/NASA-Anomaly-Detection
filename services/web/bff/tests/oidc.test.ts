/**
 * OIDC Authorization Code + PKCE flow tests against the local mock IdP
 * (Phase 2 Option C; PHASE2_OIDC_SCOPE.md D2/D3/D4/D7). No real network:
 * the mock serves discovery/JWKS/authorize/token with an ephemeral RSA
 * keypair generated in-test, and genuinely verifies the PKCE verifier.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";
import { startMockIdp, type MockIdp } from "./helpers/mockIdp";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));
const REDIRECT_URI = "http://localhost:4000/api/v1/auth/callback";
const POST_LOGIN = "http://localhost:3000/candidates";
const REASONABLE =
  "Visually inspected the difference cutout; clean residual, no catalog counterpart.";

let idp: MockIdp;
let app: FastifyInstance;

beforeEach(async () => {
  idp = await startMockIdp();
  app = await buildApp({
    mockDir: MOCK_DIR,
    authMode: "oidc",
    oidcIssuer: idp.issuer,
    oidcClientId: idp.clientId,
    oidcClientSecret: idp.clientSecret,
    oidcRedirectUri: REDIRECT_URI,
    postLoginPath: POST_LOGIN,
  });
});

afterEach(async () => {
  await app.close();
  await idp.stop();
});

/** Hit /api/v1/auth/login, follow the mock IdP auto-approve, and return the
 *  callback URL (code + state) the BFF would receive. */
async function loginRedirect() {
  const res = await app.inject({ method: "GET", url: "/api/v1/auth/login" });
  expect(res.statusCode).toBe(302);
  const location = res.headers.location as string;
  const authorizeRes = await fetch(location, { redirect: "manual" });
  expect(authorizeRes.status).toBe(302);
  const callbackUrl = new URL(authorizeRes.headers.get("location") ?? "");
  return { res, location, callbackUrl };
}

function callbackPath(url: URL): string {
  return url.pathname + url.search;
}

function cookieFrom(res: { headers: Record<string, unknown> }): string {
  const setCookie = res.headers["set-cookie"];
  const raw = Array.isArray(setCookie)
    ? (setCookie[0] as string | undefined)
    : (setCookie as string | undefined);
  expect(raw, "expected a set-cookie header").toBeTruthy();
  return (raw as string).split(";")[0];
}

describe("OIDC login redirect (D3)", () => {
  it("redirects to the IdP authorize URL with response_mode=query, S256, state, nonce, scopes", async () => {
    const { location } = await loginRedirect();
    const u = new URL(location);
    expect(u.pathname).toBe("/authorize");
    expect(u.searchParams.get("response_type")).toBe("code");
    expect(u.searchParams.get("response_mode")).toBe("query");
    expect(u.searchParams.get("client_id")).toBe(idp.clientId);
    expect(u.searchParams.get("redirect_uri")).toBe(REDIRECT_URI);
    expect(u.searchParams.get("scope")).toBe("openid profile email");
    expect(u.searchParams.get("code_challenge_method")).toBe("S256");
    expect(u.searchParams.get("code_challenge")).toMatch(/^[A-Za-z0-9_-]{43,}$/);
    expect(u.searchParams.get("state")).toMatch(/^[A-Za-z0-9_-]{40,}$/);
    expect(u.searchParams.get("nonce")).toMatch(/^[A-Za-z0-9_-]{40,}$/);
  });
});

describe("OIDC callback (D3)", () => {
  it("success: sets an HttpOnly session cookie + redirects to the post-login path", async () => {
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(302);
    expect(res.headers.location).toBe(POST_LOGIN);
    const raw = Array.isArray(res.headers["set-cookie"])
      ? res.headers["set-cookie"][0]
      : res.headers["set-cookie"];
    expect(raw).toContain("astra_session=");
    expect(raw).toContain("HttpOnly");
    expect(raw).toContain("SameSite=Lax");

    // The session is usable: roles mapped from the claim, CSRF present.
    const cookie = cookieFrom(res);
    const sess = await app.inject({
      method: "GET",
      url: "/api/v1/auth/session",
      headers: { cookie },
    });
    expect(sess.statusCode).toBe(200);
    expect(sess.json().subject).toBe("mock-user-1");
    expect(sess.json().roles).toEqual(["reviewer"]);
    expect(sess.json().csrf_token).toMatch(/^[A-Za-z0-9_-]{40,}$/);
    expect(idp.tokenExchanges).toBe(1); // server-side exchange happened
  });

  it("rejects an unknown state (400 INVALID_STATE, no cookie)", async () => {
    const { callbackUrl } = await loginRedirect();
    const url = new URL(callbackUrl);
    url.searchParams.set("state", "not-a-real-state");
    const res = await app.inject({ method: "GET", url: callbackPath(url) });
    expect(res.statusCode).toBe(400);
    expect(res.json().code).toBe("INVALID_STATE");
    expect(res.headers["set-cookie"]).toBeUndefined();
  });

  it("rejects a missing code (400 MISSING_CODE_OR_STATE)", async () => {
    const { callbackUrl } = await loginRedirect();
    const url = new URL(callbackUrl);
    url.searchParams.delete("code");
    const res = await app.inject({ method: "GET", url: callbackPath(url) });
    expect(res.statusCode).toBe(400);
    expect(res.json().code).toBe("MISSING_CODE_OR_STATE");
  });

  it("rejects a bad nonce (401 OIDC_ID_TOKEN_NONCE)", async () => {
    idp.flags.failNonce = true;
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("OIDC_ID_TOKEN_NONCE");
    expect(res.headers["set-cookie"]).toBeUndefined();
  });

  it("rejects a bad audience (401 OIDC_ID_TOKEN_AUD)", async () => {
    idp.flags.failAud = true;
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("OIDC_ID_TOKEN_AUD");
  });

  it("rejects a bad signature (401 OIDC_ID_TOKEN_SIGNATURE)", async () => {
    idp.flags.failSignature = true;
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("OIDC_ID_TOKEN_SIGNATURE");
  });

  it("rejects an expired token (401 OIDC_ID_TOKEN_EXP)", async () => {
    idp.flags.expireToken = true;
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(401);
    expect(res.json().code).toBe("OIDC_ID_TOKEN_EXP");
  });
});

describe("role mapping (D4)", () => {
  it("maps claim roles to app roles; reader -> read_only, unknown ignored", async () => {
    idp.flags.roles = ["reader", "weird-claim"];
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    expect(res.statusCode).toBe(302);
    const sess = await app.inject({
      method: "GET",
      url: "/api/v1/auth/session",
      headers: { cookie: cookieFrom(res) },
    });
    expect(sess.json().roles).toEqual(["read_only"]);
  });

  it("a read_only session cannot POST review actions (403 REVIEW_ROLE_REQUIRED)", async () => {
    idp.flags.roles = ["reader"];
    const { callbackUrl } = await loginRedirect();
    const res = await app.inject({ method: "GET", url: callbackPath(callbackUrl) });
    const cookie = cookieFrom(res);
    const sessBody = (
      await app.inject({
        method: "GET",
        url: "/api/v1/auth/session",
        headers: { cookie },
      })
    ).json();
    const post = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        cookie,
        "x-csrf-token": sessBody.csrf_token,
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
      },
      payload: JSON.stringify({ action: "CONFIRM_UNIDENTIFIED", rationale: REASONABLE }),
    });
    expect(post.statusCode).toBe(403);
    expect(post.json().code).toBe("REVIEW_ROLE_REQUIRED");
  });
});

describe("oidc mode ignores the dev header (D1)", () => {
  it("X-Dev-User has no effect (no session -> 401 even with the header)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/candidates",
      headers: { "x-dev-user": "alice" },
    });
    expect(res.statusCode).toBe(401);
  });
});