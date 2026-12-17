import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { loginViaMockIdp } from "./helpers/auth";

/**
 * Page-level WCAG 2.1 AA audit (Phase 2 Tract 3): axe-core against the
 * live pages via @axe-core/playwright. Target tags per parent 11.d:
 * wcag2a, wcag2aa, wcag21aa. Login reuses the shared mock-IdP helper
 * (no re-implementation). Violations are logged (audit trail for
 * PHASE2_WCAG_AUDIT.md) and asserted empty - no rules disabled.
 */
const TAGS = ["wcag2a", "wcag2aa", "wcag21aa"];

async function auditPage(page: Page, name: string): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  if (results.violations.length > 0) {
    console.log(
      `[axe-baseline] ${name}: ` +
        JSON.stringify(
          results.violations.map((v) => ({
            rule: v.id,
            impact: v.impact,
            nodes: v.nodes.length,
            targets: v.nodes.map((n) => n.target).slice(0, 3),
          })),
        ),
    );
  }
  expect(results.violations, `${name}: axe violations (wcag2a/aa/21aa)`).toEqual([]);
}

test("WCAG 2.1 AA: /candidates list", async ({ page }) => {
  await loginViaMockIdp(page);
  await expect(page.getByTestId("candidate-row-candidate_2")).toBeVisible({ timeout: 30_000 });
  await auditPage(page, "candidates-list");
});

test("WCAG 2.1 AA: candidate detail", async ({ page }) => {
  await loginViaMockIdp(page);
  await page.goto("/candidates/candidate_2");
  await expect(page.getByTestId("candidate-detail")).toBeVisible({ timeout: 90_000 });
  await auditPage(page, "candidate-detail");
});

test("WCAG 2.1 AA: signed-out state (AuthBar + error banner)", async ({ page }) => {
  await page.goto("/candidates");
  await expect(page.getByTestId("auth-logged-out")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("login-button")).toBeVisible({ timeout: 30_000 });
  await auditPage(page, "candidates-signed-out");
});