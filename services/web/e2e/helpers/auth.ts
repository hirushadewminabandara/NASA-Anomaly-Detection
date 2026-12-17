import { type Page } from "@playwright/test";

/**
 * Shared OIDC login helper (Tract 3): start the login at the BFF, which
 * 302s to the mock IdP (auto-approve), back through the callback, and
 * lands on /candidates with the session cookie set. Reused by the smoke
 * spec and the a11y spec - do NOT re-implement login elsewhere.
 */
export async function loginViaMockIdp(page: Page): Promise<void> {
  await page.goto("http://localhost:4000/api/v1/auth/login");
  await page.waitForURL("**/candidates", { timeout: 30_000 });
}