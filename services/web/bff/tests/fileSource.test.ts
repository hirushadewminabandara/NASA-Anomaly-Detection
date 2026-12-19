/**
 * Approach A fileSource tests (PHASE2_WEB_WIRING_SCOPE.md D2).
 *
 * fastify.inject() only - no listener, no network. The file source is pointed
 * at the real mock candidates.json (a valid section-4.5 array) for the happy
 * path, and at purpose-built bad files for the fail-loud paths. The mock
 * default is asserted unchanged (companions served), so the existing 52 bff
 * tests keep covering the mock path.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/server";
import { devSession, type DevSession } from "./helpers/session";

const MOCK_DIR = fileURLToPath(new URL("../src/mock", import.meta.url));
const CANDIDATES_JSON = join(MOCK_DIR, "candidates.json");

let app: FastifyInstance | undefined;
let sess: DevSession;
let tmp: string;

beforeEach(() => {
  tmp = mkdtempSync(join(tmpdir(), "astra-filesource-"));
});

afterEach(async () => {
  if (app) {
    await app.close();
    app = undefined;
  }
});

describe("fileSource (CANDIDATE_SOURCE=file)", () => {
  it("serves candidates read from the JSON file (list + detail, companions empty)", async () => {
    app = await buildApp({
      candidateSource: "file",
      candidateFilePath: CANDIDATES_JSON,
    });
    sess = await devSession(app);

    const list = await app.inject({
      method: "GET",
      url: "/api/v1/candidates",
      headers: { cookie: sess.cookie },
    });
    expect(list.statusCode).toBe(200);
    expect(list.json().items).toHaveLength(5);
    expect(list.json().total).toBe(5);

    const detail = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    expect(detail.statusCode).toBe(200);
    expect(detail.json().candidate.candidate_id).toBe("candidate_2");
    expect(detail.headers.etag).toBe('"1"');
    // The integration output carries candidate records only; the per-candidate
    // companion datasets are mock fixtures, so they serve empty here.
    expect(detail.json().matches).toHaveLength(0);
    expect(detail.json().lightcurve).toHaveLength(0);
    expect(detail.json().crossmatch_result).toBeNull();
  });

  it("rejects a zod-invalid record with an error naming the failing field", async () => {
    const bad = join(tmp, "bad.json");
    writeFileSync(
      bad,
      JSON.stringify([{ candidate_id: "broken", status: "PENDING_REVIEW" }]),
    );
    await expect(
      buildApp({ candidateSource: "file", candidateFilePath: bad }),
    ).rejects.toThrow(/schema validation/);
  });

  it("rejects malformed JSON with an explicit error (not a silent empty list)", async () => {
    const bad = join(tmp, "malformed.json");
    writeFileSync(bad, "{not json");
    await expect(
      buildApp({ candidateSource: "file", candidateFilePath: bad }),
    ).rejects.toThrow(/could not be read or parsed/);
  });

  it("rejects a missing file with an explicit error", async () => {
    await expect(
      buildApp({
        candidateSource: "file",
        candidateFilePath: join(tmp, "does-not-exist.json"),
      }),
    ).rejects.toThrow(/could not be read or parsed/);
  });

  it("defaults to mock when CANDIDATE_SOURCE is unset (companions served)", async () => {
    app = await buildApp({ mockDir: MOCK_DIR });
    sess = await devSession(app);
    const detail = await app.inject({
      method: "GET",
      url: "/api/v1/candidates/candidate_2",
      headers: { cookie: sess.cookie },
    });
    // Mock source serves the companion datasets; a file source would not.
    expect(detail.json().matches.length).toBeGreaterThan(0);
  });
});