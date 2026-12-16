import { defineConfig, devices } from "@playwright/test";

/**
 * E2E config (task R12 + Phase 2 Option C).
 *
 * THREE webServer entries, started in order:
 *   1. mock OIDC IdP   (node mock-idp/server.mjs, port 4100)
 *   2. BFF             (oidc mode, pointed at the mock IdP, port 4000)
 *   3. frontend        (Next.js dev, port 3000)
 *
 * reuseExistingServer is off so every run gets fresh in-memory state (the
 * BFF's sessions + mock store, the IdP's ephemeral keypair). The smoke test
 * drives the full OIDC login: BFF /auth/login -> mock /authorize (auto-
 * approve) -> BFF /callback (session cookie) -> frontend /candidates.
 *
 * RUNBOOK - stale-process cleanup: a stale `node` holding :4000, :3000 or
 * :4100 breaks webServer startup. Before a run, check and stop stale
 * listeners (services/web/README.md documents the exact commands).
 */
export default defineConfig({
  testDir: ".",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node mock-idp/server.mjs",
      cwd: ".",
      url: "http://localhost:4100/.well-known/openid-configuration",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        MOCK_IDP_PORT: "4100",
        MOCK_IDP_CLIENT_ID: "astra-bff",
        MOCK_IDP_ROLES: "reviewer",
      },
    },
    {
      command: "npm run start",
      cwd: "../bff",
      url: "http://localhost:4000/api/v1/auth/session",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        BFF_PORT: "4000",
        BFF_HOST: "127.0.0.1",
        AUTH_MODE: "oidc",
        OIDC_ISSUER: "http://localhost:4100",
        OIDC_CLIENT_ID: "astra-bff",
        OIDC_CLIENT_SECRET: "e2e-secret",
        OIDC_REDIRECT_URI: "http://localhost:4000/api/v1/auth/callback",
        OIDC_SCOPES: "openid profile email",
        POST_LOGIN_PATH: "http://localhost:3000/candidates",
        CORS_ORIGINS: "http://localhost:3000",
      },
    },
    {
      command: "npm run dev",
      cwd: "../frontend",
      url: "http://localhost:3000/candidates",
      reuseExistingServer: false,
      timeout: 180_000,
      env: {
        NEXT_PUBLIC_BFF_URL: "http://localhost:4000",
      },
    },
  ],
});
