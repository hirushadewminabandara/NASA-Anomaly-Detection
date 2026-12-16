/**
 * Auth: session-derived actor + CSRF enforcement (Phase 2 Option C).
 *
 * Replaces the Phase 1 per-request dev stub (X-Dev-User / DEV_USER with a
 * fixed "reviewer" role - services/web/TODO.md note 28). The actor now
 * comes ONLY from the server-side session (astra_session cookie); the
 * X-Dev-User header is no longer read in either auth mode (scope note
 * D1/D6 - spoofed role elevation is never accepted).
 *
 * Global preHandler (runs before every route):
 *   1. parse the session cookie -> req.actor / req.session (or null)
 *   2. require a session on all /api/v1/* except the public auth endpoints
 *      (401 problem+json otherwise)
 *   3. require a valid X-CSRF-Token on state-changing authenticated
 *      endpoints (403 problem+json on missing/mismatch) - enforced in BOTH
 *      modes so tests prove the real path (D3/D6)
 *
 * The reviewer/pi_admin role guard for review-actions lives on the route
 * itself (routes/reviewActions.ts) so the requirement is explicit there.
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import type { BffConfig } from "./config";
import { sendProblem } from "./lib/problem";
import { parseCookies, type Session, SessionStore } from "./session/store";
import type { Actor } from "./types";

declare module "fastify" {
  interface FastifyRequest {
    actor: Actor | null;
    session: Session | null;
  }
}

/** Public (session-exempt) API paths - the login entry points. */
const PUBLIC_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/callback",
  "/api/v1/auth/dev-login",
]);

const STATE_CHANGING = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export function registerAuth(
  app: FastifyInstance,
  cfg: BffConfig,
  sessions: SessionStore,
): void {
  app.decorateRequest("actor", null);
  app.decorateRequest("session", null);
  app.addHook("preHandler", async (req: FastifyRequest, reply: FastifyReply) => {
    const url = req.url.split("?")[0];

    // 1. actor + session from the cookie (never from headers - D1/D6).
    const cookies = parseCookies(req.headers.cookie);
    const session = sessions.get(cookies[cfg.session.cookieName]);
    req.session = session;
    req.actor = session
      ? {
          subject: session.subject,
          roles: session.roles,
          email: session.email,
          name: session.name,
        }
      : null;

    if (!url.startsWith("/api/v1/")) return;
    if (PUBLIC_PATHS.has(url)) return;
    // CORS preflight must never require a session (handled by @fastify/cors).
    if (req.method === "OPTIONS") return;

    // 2. session required on all other API routes (D5).
    if (!session) {
      await sendProblem(reply, {
        status: 401,
        code: "UNAUTHENTICATED",
        title: "Authentication required",
        detail: "A valid session is required (OIDC login, or dev-login in dev mode)",
        instance: url,
      });
      return;
    }

    // 3. CSRF on state-changing authenticated endpoints (D3, both modes).
    if (STATE_CHANGING.has(req.method)) {
      const csrf = req.headers["x-csrf-token"];
      if (typeof csrf !== "string" || csrf !== session.csrfToken) {
        await sendProblem(reply, {
          status: 403,
          code: "CSRF_TOKEN_MISSING_OR_MISMATCH",
          title: "CSRF validation failed",
          detail: "X-CSRF-Token header must match the session CSRF token",
          instance: url,
        });
      }
    }
  });
}
