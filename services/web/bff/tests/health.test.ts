/**
 * /health endpoint tests (post-queue cleanup, 2026-12-17).
 *
 * /health must answer 200 without a session (it lives outside the
 * /api/v1/* auth preHandler) - the K8s probes and compose healthcheck
 * depend on it. The second test is a regression guard: the auth hook on
 * /api/v1/* must stay intact. fastify.inject() only - no HTTP listener,
 * no network.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));

let app: FastifyInstance;

beforeEach(async () => {
  app = await buildApp({ mockDir: MOCK_DIR });
});

afterEach(async () => {
  await app.close();
});

describe("GET /health", () => {
  it("returns 200 {status: ok} without a session", async () => {
    const res = await app.inject({ method: "GET", url: "/health" });
    expect(res.statusCode).toBe(200);
    expect(res.json()).toEqual({ status: "ok", service: "astra-web-bff" });
  });

  it("leaves the /api/v1/* auth hook intact (protected route still 401)", async () => {
    const res = await app.inject({ method: "GET", url: "/api/v1/candidates" });
    expect(res.statusCode).toBe(401);
  });
});
