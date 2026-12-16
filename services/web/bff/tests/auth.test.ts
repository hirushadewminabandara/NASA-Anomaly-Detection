/**
 * Dev-mode auth stub tests (task AC1 "auth stub sets actor", R9).
 *
 * The stub reads X-Dev-User (or the DEV_USER default) and sets
 * actor = {subject: "dev:<user>", role: "reviewer"} in the request
 * context. Real OIDC is deferred (services/web/TODO.md).
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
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

describe("dev-mode auth stub", () => {
  it("sets the default dev actor on every request (R9)", async () => {
    const res = await app.inject({ method: "GET", url: "/api/v1/session" });
    expect(res.statusCode).toBe(200);
    expect(res.json().actor).toEqual({
      subject: "dev:dev-reviewer",
      role: "reviewer",
    });
  });

  it("lets X-Dev-User override the dev user per request (R9)", async () => {
    const res = await app.inject({
      method: "GET",
      url: "/api/v1/session",
      headers: { "x-dev-user": "alice" },
    });
    expect(res.json().actor).toEqual({
      subject: "dev:alice",
      role: "reviewer",
    });
  });

  it("honours the DEV_USER config default", async () => {
    const custom = await buildApp({ mockDir: MOCK_DIR, devUser: "pi-admin" });
    try {
      const res = await custom.inject({ method: "GET", url: "/api/v1/session" });
      expect(res.json().actor).toEqual({
        subject: "dev:pi-admin",
        role: "reviewer",
      });
    } finally {
      await custom.close();
    }
  });

  it("records the acting dev user in the review-action audit trail (R9)", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/api/v1/candidates/candidate_2/review-actions",
      headers: {
        "content-type": "application/json",
        "if-match": '"1"',
        "idempotency-key": randomUUID(),
        "x-dev-user": "bob",
      },
      payload: JSON.stringify({
        action: "CONFIRM_UNIDENTIFIED",
        rationale:
          "Checked the light curve and cutouts; residual is clean and isolated.",
      }),
    });
    expect(res.statusCode).toBe(201);
    expect(res.json().candidate.review.last_action.actor).toBe("dev:bob");
  });
});
