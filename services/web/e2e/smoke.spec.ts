import { expect, test } from "@playwright/test";

/**
 * Phase 1 web UI smoke test (task AC3):
 *   load /candidates -> 5 rows
 *   click candidate_2 (PENDING_REVIEW P0)
 *   detail loads, every block visible
 *   fill rationale, click CONFIRM_UNIDENTIFIED
 *   status changes to CONFIRMED_UNIDENTIFIED (detail + list)
 *
 * Both servers are started by playwright.config.ts webServer entries.
 * The BFF keeps state in memory, so the list refetch after the commit
 * reflects the new status without any restart.
 */
test("list -> detail -> confirm -> state change", async ({ page }) => {
  await page.goto("/candidates");

  // Five candidate rows.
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

  // Fill the rationale (10-10,000 chars) and confirm.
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
