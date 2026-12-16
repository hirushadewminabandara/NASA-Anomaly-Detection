/**
 * Fastify app factory + entry point (task R14/R15).
 *
 * buildApp() is exported so tests can use fastify.inject() with zero
 * HTTP listeners and zero network (task R12/R13). Running the file
 * directly starts the listener (tsx src/server.ts).
 *
 * Configuration is env-driven (config.ts): BFF_PORT, BFF_HOST, DEV_USER,
 * CORS_ORIGINS, MOCK_DATA_DIR.
 */

import Fastify, { type FastifyInstance } from "fastify";
import cors from "@fastify/cors";
import { loadConfig } from "./config";
import { registerAuth } from "./auth";
import { registerProblemHandling } from "./lib/problem";
import { MockStore } from "./mock/store";
import { registerCandidateRoutes } from "./routes/candidates";
import { registerReviewActionRoutes } from "./routes/reviewActions";
import { registerMockCutoutRoutes } from "./routes/mockCutouts";

export interface BuildAppOptions {
  port?: number;
  host?: string;
  devUser?: string;
  corsOrigins?: string[];
  mockDir?: string;
}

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
    credentials: false,
    methods: ["GET", "POST", "OPTIONS"],
    // Cross-origin JS can only read CORS-safelisted response headers by
    // default; the review contract (task R2) needs the ETag, so it must
    // be explicitly exposed. NOTE: @fastify/cors v10 names this option
    // `exposedHeaders` (with a "d") - the misspelling is silently ignored.
    exposedHeaders: ["ETag"],
    // Explicit preflight allowlist (not relying on fastify/cors
    // request-header reflection defaults).
    allowedHeaders: [
      "Content-Type",
      "If-Match",
      "Idempotency-Key",
      "X-Dev-User",
    ],
  });

  registerAuth(app, cfg.devUser);
  registerProblemHandling(app);

  // Fresh store per app instance: review mutations and the idempotency
  // cache live in memory and die with the process (task R13).
  const store = new MockStore(cfg.mockDir);

  registerCandidateRoutes(app, store);
  registerReviewActionRoutes(app, store);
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
      console.log(`astra-web BFF listening on ${address} (mock data: ${cfg.mockDir})`);
      console.log(`dev user: ${cfg.devUser} | CORS allowlist: ${cfg.corsOrigins.join(", ")}`);
    })
    .catch((err) => {
      console.error("BFF failed to start:", err);
      process.exit(1);
    });
}
