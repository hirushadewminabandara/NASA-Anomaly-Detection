/**
 * Test helper: mint a dev-mode session via POST /api/v1/auth/dev-login and
 * return the cookie + CSRF token for authenticated test requests
 * (Phase 2 Option C; PHASE2_OIDC_SCOPE.md D6).
 */

import type { FastifyInstance } from "fastify";

export interface DevSession {
  cookie: string;
  csrfToken: string;
  subject: string;
  roles: string[];
}

export async function devSession(
  app: FastifyInstance,
  opts: { user?: string; role?: string } = {},
): Promise<DevSession> {
  const res = await app.inject({
    method: "POST",
    url: "/api/v1/auth/dev-login",
    headers: { "content-type": "application/json" },
    payload: JSON.stringify(opts),
  });
  if (res.statusCode !== 200) {
    throw new Error(`dev-login failed: ${res.statusCode} ${res.body}`);
  }
  const setCookie = res.headers["set-cookie"];
  const raw = Array.isArray(setCookie) ? setCookie[0] : setCookie;
  if (!raw) {
    throw new Error("dev-login returned no set-cookie header");
  }
  const body = res.json();
  return {
    cookie: raw.split(";")[0],
    csrfToken: body.csrf_token,
    subject: body.subject,
    roles: body.roles,
  };
}

/** Headers carrying a session cookie (for GET / state-changing requests). */
export function cookieHeaders(cookie: string): Record<string, string> {
  return { cookie };
}
