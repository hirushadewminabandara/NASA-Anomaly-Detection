/**
 * Dev-mode auth stub (task R9).
 *
 * There is NO real OIDC here: the BFF reads the X-Dev-User request header
 * (or the DEV_USER env default, "dev-reviewer") and sets
 *   actor = { subject: "dev:<user>", role: "reviewer" }
 * in the request context. Real OIDC (Authorization Code + PKCE, HttpOnly
 * sessions, CSRF, RBAC per parent section 11.1/12.1) is deferred - see
 * services/web/TODO.md. The role is fixed to "reviewer" so the dev stub
 * can exercise the review-action endpoints; role-based denial is not
 * simulated in this scaffold.
 */

import type { FastifyInstance, FastifyRequest } from "fastify";
import type { DevActor } from "./types";

declare module "fastify" {
  interface FastifyRequest {
    actor: DevActor | null;
  }
}

export function registerAuth(app: FastifyInstance, devUser: string): void {
  app.decorateRequest("actor", null);
  app.addHook("preHandler", async (req: FastifyRequest) => {
    const header = req.headers["x-dev-user"];
    const user =
      typeof header === "string" && header.trim() !== "" ? header.trim() : devUser;
    req.actor = { subject: `dev:${user}`, role: "reviewer" };
  });
}
