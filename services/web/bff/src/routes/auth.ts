/**
 * Auth routes (Phase 2 Option C, PHASE2_OIDC_SCOPE.md D5).
 *
 *   GET  /api/v1/auth/login      oidc: 302 to the IdP authorize URL
 *                                (response_mode=query, S256, state, nonce);
 *                                dev: 404 problem (use dev-login)
 *   GET  /api/v1/auth/callback   validate state/nonce (single-use, TTL),
 *                                exchange code server-side, verify ID token,
 *                                create session, set cookie, 302 to
 *                                POST_LOGIN_PATH. Failure -> 401/400
 *                                problem+json, no cookie.
 *   GET  /api/v1/auth/session    200 {subject, email?, name?, roles,
 *                                csrf_token, expires_at} | 401
 *   POST /api/v1/auth/logout     session + CSRF (enforced globally);
 *                                destroys the session, clears the cookie, 204
 *   POST /api/v1/auth/dev-login  dev mode only (404 in oidc); mints a dev
 *                                session ({user?, role?})
 *
 * The global auth hook (auth.ts) handles session-required + CSRF for these
 * paths; login/callback/dev-login are public (no session yet), logout is
 * session+CSRF protected.
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { APP_ROLES, type BffConfig } from "../config";
import { generatePkce, OidcClient, OidcError, randomToken } from "../oidc/client";
import { sendProblem } from "../lib/problem";
import { mapRoles } from "../roles";
import { type Session, SessionStore, serializeCookie } from "../session/store";

interface LoginState {
  nonce: string;
  codeVerifier: string;
  createdAt: number; // epoch ms
}

interface SessionPayload {
  subject: string;
  email?: string;
  name?: string;
  roles: string[];
  csrf_token: string;
  expires_at: string;
}

function sessionPayload(session: Session): SessionPayload {
  const payload: SessionPayload = {
    subject: session.subject,
    roles: session.roles,
    csrf_token: session.csrfToken,
    expires_at: new Date(session.expiresAt).toISOString(),
  };
  if (session.email !== undefined) payload.email = session.email;
  if (session.name !== undefined) payload.name = session.name;
  return payload;
}

export function registerAuthRoutes(
  app: FastifyInstance,
  cfg: BffConfig,
  sessions: SessionStore,
  oidc: OidcClient | null,
): void {
  const loginStates = new Map<string, LoginState>();
  const cookieName = cfg.session.cookieName;
  const cookieBase = {
    httpOnly: true,
    sameSite: "Lax" as const,
    secure: cfg.session.cookieSecure,
    path: "/",
  };

  function setSessionCookie(reply: FastifyReply, sessionId: string): void {
    reply.header(
      "set-cookie",
      serializeCookie(cookieName, sessionId, {
        ...cookieBase,
        maxAgeSeconds: cfg.session.ttlHours * 3600,
      }),
    );
  }

  function clearSessionCookie(reply: FastifyReply): void {
    reply.header(
      "set-cookie",
      serializeCookie(cookieName, "", { ...cookieBase, maxAgeSeconds: 0 }),
    );
  }

  function pruneLoginStates(): void {
    const cutoff = Date.now() - cfg.session.loginStateTtlS * 1000;
    for (const [state, ls] of loginStates) {
      if (ls.createdAt < cutoff) loginStates.delete(state);
    }
  }

  // ---- GET /api/v1/auth/login ------------------------------------------
  app.get("/api/v1/auth/login", async (req: FastifyRequest, reply: FastifyReply) => {
    reply.header("cache-control", "no-store");
    if (cfg.authMode === "dev" || !oidc) {
      return sendProblem(reply, {
        status: 404,
        code: "DEV_MODE_NO_IDP",
        title: "OIDC login unavailable in dev mode",
        detail: "AUTH_MODE=*** - use POST /api/v1/auth/dev-login to obtain a session",
        instance: req.url,
      });
    }
    const state = randomToken(32);
    const nonce = randomToken(32);
    const { verifier, challenge } = generatePkce();
    loginStates.set(state, { nonce, codeVerifier: verifier, createdAt: Date.now() });
    pruneLoginStates();
    const url = await oidc.authorizeUrl({ state, nonce, codeChallenge: challenge });
    return reply.code(302).redirect(url);
  });

  // ---- GET /api/v1/auth/callback ---------------------------------------
  app.get("/api/v1/auth/callback", async (req: FastifyRequest, reply: FastifyReply) => {
    reply.header("cache-control", "no-store");
    const q = req.query as {
      code?: string;
      state?: string;
      error?: string;
      error_description?: string;
    };
    if (q.error) {
      return sendProblem(reply, {
        status: 400,
        code: "OIDC_PROVIDER_ERROR",
        title: "OIDC login failed",
        detail: `IdP returned ${q.error}${q.error_description ? `: ${q.error_description}` : ""}`,
        instance: req.url,
      });
    }
    const { code, state } = q;
    if (!code || !state) {
      return sendProblem(reply, {
        status: 400,
        code: "MISSING_CODE_OR_STATE",
        title: "OIDC login failed",
        detail: "callback requires both code and state",
        instance: req.url,
      });
    }
    const loginState = loginStates.get(state);
    if (!loginState) {
      return sendProblem(reply, {
        status: 400,
        code: "INVALID_STATE",
        title: "OIDC login failed",
        detail: "unknown or already-used login state",
        instance: req.url,
      });
    }
    loginStates.delete(state); // single-use
    if (Date.now() - loginState.createdAt > cfg.session.loginStateTtlS * 1000) {
      return sendProblem(reply, {
        status: 400,
        code: "LOGIN_STATE_EXPIRED",
        title: "OIDC login failed",
        detail: "login state expired",
        instance: req.url,
      });
    }
    if (!oidc || !cfg.oidc) {
      return sendProblem(reply, {
        status: 500,
        code: "OIDC_NOT_CONFIGURED",
        title: "OIDC misconfigured",
        detail: "callback reached without an OIDC client",
        instance: req.url,
      });
    }

    let claims;
    try {
      const tokens = await oidc.exchangeCode(code, loginState.codeVerifier);
      claims = await oidc.verifyIdToken(tokens.id_token, loginState.nonce);
    } catch (exc) {
      const code = exc instanceof OidcError ? exc.code : "oidc_error";
      return sendProblem(reply, {
        status: 401,
        code: `OIDC_${code.toUpperCase()}`,
        title: "ID token validation failed",
        detail: (exc as Error).message,
        instance: req.url,
      });
    }

    const roles = mapRoles(claims, cfg.oidc.roleClaim, cfg.oidc.roleMapping);
    const session = sessions.create({
      subject: claims.sub,
      email: claims.email,
      name: claims.name,
      roles,
    });
    setSessionCookie(reply, session.id);
    return reply.code(302).redirect(cfg.session.postLoginPath);
  });

  // ---- GET /api/v1/auth/session ----------------------------------------
  app.get("/api/v1/auth/session", async (req: FastifyRequest, reply: FastifyReply) => {
    reply.header("cache-control", "no-store");
    const session = req.session;
    if (!session) {
      // The global hook already 401s unauthenticated /api/v1/* requests;
      // this is a defensive fallback (never silently returns a session).
      return sendProblem(reply, {
        status: 401,
        code: "UNAUTHENTICATED",
        title: "Authentication required",
        detail: "no active session",
        instance: req.url,
      });
    }
    return sessionPayload(session);
  });

  // ---- POST /api/v1/auth/logout ----------------------------------------
  // Session + CSRF enforced by the global hook (not a public path).
  app.post("/api/v1/auth/logout", async (req: FastifyRequest, reply: FastifyReply) => {
    reply.header("cache-control", "no-store");
    const session = req.session;
    if (session) sessions.destroy(session.id);
    clearSessionCookie(reply);
    return reply.code(204).send();
  });

  // ---- POST /api/v1/auth/dev-login (dev mode only) ---------------------
  app.post("/api/v1/auth/dev-login", async (req: FastifyRequest, reply: FastifyReply) => {
    reply.header("cache-control", "no-store");
    if (cfg.authMode !== "dev") {
      return sendProblem(reply, {
        status: 404,
        code: "DEV_LOGIN_UNAVAILABLE",
        title: "Not found",
        detail: "dev-login is only available with AUTH_MODE=*** (never in production)",
        instance: req.url,
      });
    }
    const body = (req.body ?? {}) as { user?: unknown; role?: unknown };
    const user =
      typeof body.user === "string" && body.user.trim() !== ""
        ? body.user.trim()
        : cfg.devUser;
    const role =
      typeof body.role === "string" &&
      (APP_ROLES as readonly string[]).includes(body.role)
        ? body.role
        : "reviewer";
    const session = sessions.create({ subject: `dev:${user}`, roles: [role] });
    setSessionCookie(reply, session.id);
    return sessionPayload(session);
  });
}
