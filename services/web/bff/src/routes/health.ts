/**
 * Unauthenticated health endpoint (post-queue cleanup, 2026-12-17).
 *
 * Lives OUTSIDE the /api/v1/* prefix, so the auth preHandler in auth.ts
 * (which guards /api/v1/* except the public auth endpoints) never applies -
 * no session, no CSRF. Used by the K8s liveness/readiness probes and the
 * compose healthcheck (deploy scope section 4 gap, now closed).
 */

import type { FastifyInstance } from "fastify";

export function registerHealthRoute(app: FastifyInstance): void {
  app.get("/health", async () => ({ status: "ok", service: "astra-web-bff" }));
}
