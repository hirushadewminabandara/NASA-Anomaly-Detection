# Phase 2 WCAG 2.1 AA Audit — ASTRA web

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-16 |
| Status | Automated audit complete; manual / screen-reader sign-off pending |
| Scope | services/web/** (Next.js frontend + Playwright e2e); BFF unchanged |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / MUST NOT / SHOULD per RFC 2119 |

## 1. Scope and method

**Pages and components audited.**

- Components (9): CandidateList, CandidateDetail, CutoutTriplet, LightCurveChart, CatalogMatchTable, ScoreExplanation, ProvenanceTimeline, ReviewActionBar, AuthBar.
- Pages (3): /candidates (list, signed-in), /candidates/&lt;id&gt; (detail, signed-in), /candidates signed-out (AuthBar logged-out state plus the transient loading indicators).
- The root route (/) is a server-side redirect to /candidates and has no distinct accessibility surface.

**Tooling.**

- Component level: jest-axe (axe-core) driven by Vitest + jsdom — `services/web/frontend/tests/axe-components.test.tsx`. Renders each component with representative props and asserts zero violations.
- Page level: @axe-core/playwright (axe-core) driven by Playwright + Chromium — `services/web/e2e/a11y.spec.ts`. Logs in through the shared mock-IdP helper, then runs AxeBuilder against the live pages.
- Target rules: tags `wcag2a`, `wcag2aa`, `wcag21aa` (parent §11.d, WCAG 2.1 AA). No rules are disabled and no rule is overridden.

**Test commands.**

- Component: `cd services/web/frontend` then `npm run test` (vitest run).
- Page: `cd services/web/e2e` then `npx playwright test a11y.spec.ts` (or `npm run test:e2e -w e2e` for the whole e2e workspace).

**Method note (honest boundary).** The "before" baseline was re-derived, not estimated: the pre-fix component sources (remote commit `e55a5386`) were checked out into the working copy, both audit levels were run against them, and the fixed sources were restored. Every number below is real axe-core output from those runs.

## 2. Before — baseline violations

Component level (jest-axe / jsdom). jsdom cannot evaluate `color-contrast`, so contrast is measured only at page level (see §5).

| Component | Violations | Rules | Severity |
| --- | --- | --- | --- |
| CandidateDetail | 9 nodes | aria-progressbar-name | serious |
| ScoreExplanation | 9 nodes | aria-progressbar-name | serious |
| CandidateList | 0 | — | — |
| CutoutTriplet | 0 | — | — |
| LightCurveChart | 0 | — | — |
| CatalogMatchTable | 0 | — | — |
| ProvenanceTimeline | 0 | — | — |
| ReviewActionBar | 0 | — | — |
| AuthBar | 0 | — | — |

CandidateDetail's 9 nodes are ScoreExplanation's bars: the detail screen embeds the scores panel, which renders 4 score rows (real_probability, anomaly_score, ood_score, priority) plus 5 priority_inputs (C/R/U/F/E), each an unnamed MUI LinearProgress.

Page level (@axe-core/playwright / Chromium):

| Page | Violations | Rules | Severity |
| --- | --- | --- | --- |
| /candidates list (signed-in) | 0 | — | — |
| /candidates/&lt;id&gt; detail | 11 nodes | aria-progressbar-name (9) + color-contrast (2) | serious |
| /candidates signed-out | 3 nodes | aria-progressbar-name (2) + color-contrast (1) | serious |

The 2 detail-page color-contrast nodes are outlined primary chips (#6366f1 text/border on the #111a2e paper background); the signed-out node is the outlined primary "Log in" button. The signed-out aria-progressbar-name nodes are the transient list loading bar and spinner.

## 3. Fixes applied

| Rule | Where | Change | Rationale |
| --- | --- | --- | --- |
| aria-progressbar-name | ScoreExplanation (ScoreRow x4 + priority_inputs x5 = 9 bars) | aria-hidden on both bar templates | Decorative; the adjacent label + monospace value carry the meaning as text (never color-only) |
| aria-progressbar-name | AuthBar loading spinner (sole content of the state) | aria-label "Loading session" | Sole content of the state, so it MUST expose an accessible name |
| aria-progressbar-name | CandidateList loading LinearProgress + CircularProgress | aria-hidden | Redundant with the "Loading candidates..." text |
| aria-progressbar-name | CandidateDetail loading CircularProgress | aria-hidden | Redundant with the "Loading candidate..." text |
| aria-progressbar-name | ReviewActionBar pending spinner (Button startIcon) | aria-hidden | Decorative; the button text is the accessible name |
| color-contrast | providers.tsx primary palette token | #6366f1 to #818cf8 (indigo-400) | Outlined primary chips/button + primary text now meet AA 4.5:1 on #111a2e paper; same hue family, indigo = loading/primary semantics intact |
| (non-a11y) | e2e/smoke.spec.ts | Reuse the shared loginViaMockIdp helper | Login is not re-implemented; the a11y spec reuses the same helper |

No axe rule was disabled or overridden to reach zero.

## 4. After — re-audit results

| Page / component | Before to after |
| --- | --- |
| CandidateList | 0 to 0 |
| CandidateDetail | 9 to 0 |
| CutoutTriplet | 0 to 0 |
| LightCurveChart | 0 to 0 |
| CatalogMatchTable | 0 to 0 |
| ScoreExplanation | 9 to 0 |
| ProvenanceTimeline | 0 to 0 |
| ReviewActionBar | 0 to 0 |
| AuthBar | 0 to 0 |
| /candidates list (page) | 0 to 0 |
| /candidates/&lt;id&gt; detail (page) | 11 to 0 |
| /candidates signed-out (page) | 3 to 0 |

After state: 9 of 9 component audits and 3 of 3 page audits report zero violations under wcag2a / wcag2aa / wcag21aa.

## 5. Automated coverage boundary (honest)

Automated axe checks cover only a fraction of WCAG 2.1 AA — Deque's own guidance puts automation at roughly 30–40% of success criteria. This audit automates the testable subset only. The following are NOT covered by automation and remain human-only obligations; they are not marked "pass":

- Screen-reader user test (NVDA / VoiceOver / JAWS).
- Keyboard-only end-to-end review flow (tab order, focus traps in dialogs, Escape behaviour).
- Cognitive / reading-order / plain-language checks.
- Reflow at up to 200% zoom.
- Motion / timing checks (if animations are introduced).

Additional tooling boundary: the component-level run uses jsdom, which cannot compute color-contrast. Contrast was therefore verified only at page level (Chromium). Any component checked solely in jsdom has had its contrast unchecked.

## 6. Known false positives / accepted exceptions

None. No rule was disabled and no element was exempted. The aria-hidden treatment of redundant progressbars is a standard WCAG technique (decorative / text-redundant elements MAY be hidden from assistive technology), not a rule bypass — the semantic meaning is preserved in the adjacent text. The jsdom color-contrast limitation is a coverage boundary (§5), not a false positive.

## 7. Decisions made (minimal, conservative)

- color-contrast: lightened the primary token within the same hue family (#6366f1 to #818cf8, indigo-500 to indigo-400) rather than redesigning the palette. The standing feedback-banner semantics (emerald = success, amber = info, rose = error, indigo = loading/primary, orange = warning) are unchanged; indigo still means loading/primary.
- aria-progressbar-name: split treatment — an accessible name (aria-label) where the spinner is the sole content of a state (AuthBar), and aria-hidden where the indicator is redundant with adjacent text (list/detail/candidate loading, score bars, button startIcon). In every case the meaning is carried by text, so nothing becomes color-only and the visible-feedback system is preserved.
- ScoreExplanation bars: aria-hidden on both templates; the label + monospace numeric value already convey each score as text.

## 8. Relationship to PHASE1_VALIDATION_REPORT.md §7

PHASE1_VALIDATION_REPORT.md is frozen and lists WCAG 2.1 AA as NOT EVALUATED against the parent §8 acceptance criteria. This document is the complementary automated evaluation; the validation report is not edited. The next reviewer should read both. After this audit the honest wording is: "automated WCAG 2.1 AA audit completed with 0 violations across 9 component-level and 3 page-level audits (wcag2a/wcag2aa/wcag21aa); manual / screen-reader checks remain pending."

## 9. Sign-off block (manual audit)

| Field | Value |
| --- | --- |
| Reviewer | __________ |
| Role | __________ |
| Date | __________ |
| Manual screen-reader + keyboard checks performed | ____ |