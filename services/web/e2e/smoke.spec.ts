import { expect, test } from "@playwright/test";

/**
 * Phase 2 Option C E2E smoke test:
 *   OIDC login via the mock IdP (auto-approve) -> session cookie
 *   -> /candidates list (5 rows)
 *   -> open candidate_2 (PENDING_REVIEW P0)
 *   -> detail loads, every block visible
 *   -> fill rationale, click CONFIRM_UNIDENTIFIED (carries the CSRF token)
 *   -> status changes to CONFIRMED_UNIDENTIFIED (detail + list)
 *
 * All three servers (mock IdP, BFF in oidc mode, frontend) are started by
 * playwright.config.ts webServer entries. The BFF keeps state in memory, so
 * the list refetch after the commit reflects the new status without a
 * restart. No real network / real IdP at test time.
 */
test("OIDC login -> list -> detail -> confirm -> state change", async ({
  page,
}) => {
  // Start the OIDC login. The BFF (oidc mode) 302s to the mock IdP
  // /authorize (auto-approve), which 302s back to the BFF /callback (sets
  // the HttpOnly session cookie), which 302s to the frontend /candidates.
  // Playwright follows the whole chain.
  await page.goto("http://localhost:4000/api/v1/auth/login");
  await page.waitForURL("**/candidates", { timeout: 30_000 });

  // Five candidate rows (the session is active).
  const rows = page.locator('[data-testid^="candidate-row-"]');
  await expect(rows).toHaveCount(5);

  // Warm up dev-mode on-demand compilation for the detail route (it pulls
  // in MUI + Recharts on first compile). This keeps the click assertion
  // below measuring UX, not compiler latency.
  await page.goto("/candidates/candidate_2");
  await expect(page.getByTestId("candidate-detail")).toBeVisible({
    timeout: 90_000,
  });
  await page.goto("/candidates");
  await expect(rows).toHaveCount(5);

  // Open candidate_2 (PENDING_REVIEW, P0).
  await page.getByTestId("candidate-row-candidate_2").click();
  await expect(page).toHaveURL(/\/candidates\/candidate_2$/, {
    timeout: 15_000,
  });

  // Detail loads with every block visible.
  await expect(page.getByTestId("candidate-detail")).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByTestId("candidate-status")).toContainText(
    "PENDING_REVIEW",
  );
  await expect(page.getByTestId("cutout-triplet")).toBeVisible();
  await expect(page.getByTestId("cutout-science")).toBeVisible();
  await expect(page.getByTestId("cutout-reference")).toBeVisible();
  await expect(page.getByTestId("cutout-difference")).toBeVisible();
  await expect(page.getByTestId("lightcurve-chart")).toBeVisible();
  await expect(page.getByTestId("catalog-match-table")).toBeVisible();
  await expect(page.getByTestId("score-explanation")).toBeVisible();
  await expect(page.getByTestId("provenance-timeline")).toBeVisible();
  await expect(page.getByTestId("review-action-bar")).toBeVisible();

  // Fill the rationale (10-10,000 chars) and confirm. The POST carries the
  // session CSRF token (fetched from /api/v1/auth/session) + If-Match +
  // Idempotency-Key; the mock IdP issued a reviewer role, so the role guard
  // allows the action.
  await page.getByTestId("rationale-input").fill(
    "Visually inspected the difference cutout; clean residual, no catalog counterpart.",
  );
  await page.getByTestId("confirm-button").click();

  // Success banner + status change on the detail page.
  await expect(page.getByTestId("success-banner")).toContainText(
    "Action committed",
  );
  await expect(page.getByTestId("candidate-status")).toContainText(
    "CONFIRMED_UNIDENTIFIED",
  );

  // And on the list (queries invalidated -> refetched from the BFF).
  await page.goto("/candidates");
  await expect(page.getByTestId("candidate-row-candidate_2")).toContainText(
    "CONFIRMED_UNIDENTIFIED",
  );
});
