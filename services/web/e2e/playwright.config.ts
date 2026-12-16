import { defineConfig, devices } from "@playwright/test";

/**
 * E2E config (task R12): webServer entries for BOTH servers, baseURL
 * http://localhost:3000. Playwright starts the BFF (tsx, port 4000) and
 * the Next.js dev server (port 3000) itself; reuseExistingServer is off
 * so every run gets fresh in-memory mock state (review mutations do not
 * leak between runs).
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
      command: "npm run start",
      cwd: "../bff",
      url: "http://localhost:4000/api/v1/session",
      reuseExistingServer: false,
      timeout: 60_000,
      env: { BFF_PORT: "4000", BFF_HOST: "127.0.0.1" },
    },
    {
      command: "npm run dev",
      cwd: "../frontend",
      url: "http://localhost:3000/candidates",
      reuseExistingServer: false,
      timeout: 180_000,
      env: { NEXT_PUBLIC_BFF_URL: "http://localhost:4000" },
    },
  ],
});
