/**
 * Approach A config guards (PHASE2_WEB_WIRING_SCOPE.md D3).
 *
 * loadConfig is pure (no app, no listener). The file-source mode is fail-fast:
 * CANDIDATE_SOURCE=file without CANDIDATE_FILE_PATH is a startup error in any
 * environment - which also means it is refused under NODE_ENV=production.
 * The mock default is asserted so the existing behavior is pinned.
 */
import { describe, expect, it } from "vitest";
import { loadConfig } from "../src/config";

describe("Approach A candidate-source config", () => {
  it("defaults to mock with no candidate file / journal path required", () => {
    const cfg = loadConfig({ authMode: "dev" });
    expect(cfg.candidateSource).toBe("mock");
    expect(cfg.candidateFilePath).toBeNull();
    expect(cfg.reviewJournalPath).toBeNull();
  });

  it("CANDIDATE_SOURCE=file without CANDIDATE_FILE_PATH is a startup error", () => {
    expect(() =>
      loadConfig({ candidateSource: "file", authMode: "dev" }),
    ).toThrow(/CANDIDATE_FILE_PATH is required/);
  });

  it("file mode is refused when NODE_ENV=production and the path is not set", () => {
    // authMode must be oidc in production (dev is refused there), so supply a
    // minimal issuer/client to get past the OIDC check and reach the
    // candidate-source guard.
    expect(() =>
      loadConfig({
        candidateSource: "file",
        authMode: "oidc",
        nodeEnv: "production",
        oidcIssuer: "https://idp.example.org",
        oidcClientId: "astra-bff",
      }),
    ).toThrow(/CANDIDATE_FILE_PATH is required/);
  });

  it("file mode with a path resolves it (positive control)", () => {
    const cfg = loadConfig({
      candidateSource: "file",
      candidateFilePath: "out/candidate_integrated.json",
      authMode: "dev",
    });
    expect(cfg.candidateSource).toBe("file");
    expect(cfg.candidateFilePath).toBeTruthy();
  });
});