/**
 * Fastify app factory + entry point (task R14/R15 + Phase 2 Option C).
 *
 * buildApp() is exported so tests can use fastify.inject() with zero HTTP
 * listeners and zero network. Running the file directly starts the
 * listener (tsx src/server.ts).
 *
 * Configuration is env-driven (config.ts): BFF_PORT, BFF_HOST, DEV_USER,
 * CORS_ORIGINS, MOCK_DATA_DIR, AUTH_MODE, OIDC_*, SESSION_*, POST_LOGIN_PATH.
 */

import Fastify, { type FastifyInstance } from "fastify";
import cors from "@fastify/cors";
import { loadConfig, type LoadConfigOverrides } from "./config";
import { registerAuth } from "./auth";
import { registerAuthRoutes } from "./routes/auth";
import { OidcClient } from "./oidc/client";
import { SessionStore } from "./session/store";
import { registerProblemHandling } from "./lib/problem";
import { MockStore } from "./mock/store";
import { mockSource } from "./sources/mockSource";
import { fileSource } from "./sources/fileSource";
import { jsonlReviewJournal, mockReviewJournal } from "./sources/reviewJournal";
import type { CandidateSource, ReviewJournal } from "./sources/types";
import { registerCandidateRoutes } from "./routes/candidates";
import { registerReviewActionRoutes } from "./routes/reviewActions";
import { registerMockCutoutRoutes } from "./routes/mockCutouts";
import { registerHealthRoute } from "./routes/health";

export interface BuildAppOptions extends LoadConfigOverrides {}

export async function buildApp(
  options: BuildAppOptions = {},
): Promise<FastifyInstance> {
  const cfg = loadConfig(options);

  const app = Fastify({
    logger: false,
    // Rationale bodies are capped at 10,000 chars (section 5.3); 1 MB is
    // ample headroom while rejecting pathological payloads.
    bodyLimit: 1_048_576,
  });

  await app.register(cors, {
    // Exact allowlist from config; never wildcard with credentials (12.1).
    origin: cfg.corsOrigins,
    // The session cookie rides the frontend's credentialed XHR. Same-site
    // localhost in dev (SameSite=Lax); production split-domain would need
    // SameSite=None + Secure (TODO). credentials: true + exact origin only.
    credentials: true,
    methods: ["GET", "POST", "OPTIONS"],
    // Cross-origin JS can only read CORS-safelisted response headers by
    // default; the review contract (task R2) needs the ETag, so it must
    // be explicitly exposed. NOTE: @fastify/cors v10 names this option
    // `exposedHeaders` (with a "d") - the misspelling is silently ignored.
    exposedHeaders: ["ETag"],
    // Explicit preflight allowlist. X-Dev-User is GONE (the dev stub is
    // replaced by sessions; the header is never read - scope note D1).
    // X-CSRF-Token is required on state-changing requests (D3).
    allowedHeaders: [
      "Content-Type",
      "If-Match",
      "Idempotency-Key",
      "X-CSRF-Token",
    ],
  });

  // Auth: session store + OIDC client (oidc mode only) + the global
  // actor/CSRF hook, then the auth routes.
  const sessions = new SessionStore(cfg.session.ttlHours);
  const oidc = cfg.oidc ? new OidcClient(cfg.oidc) : null;
  registerAuth(app, cfg, sessions);
  registerProblemHandling(app);
  registerHealthRoute(app); // unauthenticated /health (probes + compose healthcheck)
  registerAuthRoutes(app, cfg, sessions, oidc);

  // Approach A (PHASE2_WEB_WIRING_SCOPE.md): the candidate source + review
  // journal are injected here. The default (CANDIDATE_SOURCE=mock, no
  // REVIEW_JOURNAL_PATH) reproduces the prior behavior exactly: a fresh
  // in-memory MockStore + an in-memory journal wrapping its idempotency Map,
  // so review mutations and the idempotency cache die with the process
  // (task R13) and the 52 bff tests are unaffected.
  const store: CandidateSource =
    cfg.candidateSource === "file"
      ? fileSource(cfg.candidateFilePath as string)
      : mockSource(new MockStore(cfg.mockDir));
  const journal: ReviewJournal = cfg.reviewJournalPath
    ? jsonlReviewJournal(cfg.reviewJournalPath)
    : mockReviewJournal(store);

  registerCandidateRoutes(app, store);
  registerReviewActionRoutes(app, store, journal);
  registerMockCutoutRoutes(app, store);

  return app;
}

// Entry point detection: `tsx src/server.ts` (npm run start / dev).
const isMain =
  process.argv[1] !== undefined &&
  import.meta.url === new URL(`file:///${process.argv[1].replace(/\\/g, "/")}`).href;

if (isMain) {
  const cfg = loadConfig();
  buildApp()
    .then((app) => app.listen({ port: cfg.port, host: cfg.host }))
    .then((address) => {
      // Loud, visible startup (no silent state).
      console.log(
        `astra-web BFF listening on ${address} (candidate source: ${cfg.candidateSource}` +
          (cfg.candidateSource === "file"
            ? ` @ ${cfg.candidateFilePath}`
            : ` (mock dir: ${cfg.mockDir})`) +
          (cfg.reviewJournalPath
            ? `; review journal: ${cfg.reviewJournalPath}`
            : "; review journal: in-memory") +
          `)`,
      );
      console.log(
        `auth mode: ${cfg.authMode}` +
          (cfg.oidc
            ? ` | OIDC issuer: ${cfg.oidc.issuer}`
            : " | (dev mode: POST /api/v1/auth/dev-login)") +
          ` | CORS allowlist: ${cfg.corsOrigins.join(", ")}`,
      );
    })
    .catch((err) => {
      console.error("BFF failed to start:", err);
      process.exit(1);
    });
}
