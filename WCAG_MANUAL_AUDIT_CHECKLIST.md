# WCAG 2.1 AA — Manual Audit Checklist

**Purpose.** Complements `PHASE2_WCAG_AUDIT.md`. The automated axe run covers
only ~30–40% of WCAG 2.1 AA success criteria (Deque's own guidance); the items
below are the **human-only obligations** the audit explicitly does *not* mark
pass (`PHASE2_WCAG_AUDIT.md` §5). Perform each step on the running web app
(frontend + BFF), record the result, and complete the sign-off block (§9 of the
audit references this instrument).

**Tooling note (from the audit §5):** the component-level axe run used jsdom,
which **cannot compute color-contrast** — contrast was verified only at page
level (Chromium). Any component checked solely in jsdom has had its contrast
unchecked; spot-check those manually (item C1).

**How to use.** For each row: perform the step, mark **Pass / Fail**, add
notes, and record tester + date. A row is only "pass" when a human verifies it.

## A. Screen-reader walkthrough (NVDA + Firefox, VoiceOver + Safari)

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| A1 | Navigate to the candidate list; move by row/column with SR table navigation | The list is announced as a table with column headers and row count; rows/cols traversable | ____ | | ____ | ____ |
| A2 | Open a candidate detail; traverse the full record | Position, scores, evidence, and provenance are announced in reading order; cutouts/light-curve images have text alternatives (FITS/TPF text summaries per §8.6) | ____ | | ____ | ____ |
| A3 | Invoke a review action (confirm/reject/reclassify) and its confirm dialog | The action button, the dialog, and the result (success/error toast) are all announced; state change is conveyed | ____ | | ____ | ____ |
| A4 | Check chart/periodogram regions | Chart data tables or sonification alternatives are available where a chart conveys data (§8.6) | ____ | | ____ | ____ |

## B. Keyboard-only end-to-end flow

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| B1 | Complete list → detail → review action → back using keyboard only | The full review flow is operable without a mouse; every control is reachable and activatable | ____ | | ____ | ____ |
| B2 | Trigger single-key queue shortcuts, then enter an edit field | Shortcuts are disabled while editing and can be remapped (§8.6); no keystroke is swallowed by a field | ____ | | ____ | ____ |
| B3 | Tab through every page including open dialogs | No keyboard trap anywhere; focus always has a visible, logical next position | ____ | | ____ | ____ |

## C. Focus, contrast, and visual presentation

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| C1 | Spot-check contrast of text + controls at page level (Chromium) | Normal text ≥ 4.5:1, large text/UI ≥ 3:1; especially components only seen in jsdom | ____ | | ____ | ____ |
| C2 | Inspect focus indicator on all interactive elements | A visible focus indicator with sufficient contrast is present on every focusable element | ____ | | ____ | ____ |
| C3 | Verify focus order vs visual order | Focus (DOM) order matches the visual/reading order | ____ | | ____ | ____ |
| C4 | Set browser zoom to 200% | Content reflows with no 2-D scrolling and no loss of content/function (WCAG 1.4.10 reflow) | ____ | | ____ | ____ |
| C5 | Switch to high-contrast and dark observing themes | Both themes remain readable; status is not conveyed by color alone (non-color cues present) | ____ | | ____ | ____ |

## D. Motion, timing, and dialogs

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| D1 | Observe any animations/transitions | No auto-playing motion that cannot be paused/stopped; nothing flashes more than 3×/second | ____ | | ____ | ____ |
| D2 | Let a session/lease approach expiry | Users get warning/control over timing (no forced short timeout without warning) | ____ | | ____ | ____ |
| D3 | Open and close a confirm dialog | Dialog has `role="dialog"` + `aria-modal`; focus is trapped inside, Escape closes it, and focus returns to the trigger | ____ | | ____ | ____ |

## E. Forms, tables, and announcements

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| E1 | Inspect all form inputs (filters, review rationale, follow-up) | Every input has a visible AND programmatically-associated label; placeholder is not used as the label | ____ | | ____ | ____ |
| E2 | Submit a form with missing/invalid fields | Required fields and validation errors are announced to the SR and associated with the field | ____ | | ____ | ____ |
| E3 | Inspect data tables (candidate list, photometry, crossmatches) | Proper `th`/`scope`/`caption` semantics; header cells associated with data cells | ____ | | ____ | ____ |
| E4 | Trigger async actions (export, sign-off, review submit) | Errors and status changes are announced (`aria-live`/`role="status|alert"`); async buttons show spinner + emerald/rose/amber/indigo/orange toast feedback that is announced | ____ | | ____ | ____ |

## F. Cognitive and plain-language checks

| # | Step | Expected | Pass/Fail | Notes | Tester | Date |
|---|---|---|---|---|---|---|
| F1 | Read the review instructions + action labels as a non-expert | Plain-language, consistent navigation, predictable context; no unexplained jargon for the review flow | ____ | | ____ | ____ |

## Sign-off block (manual audit)

| Field | Value |
|---|---|
| Reviewer | __________ |
| Role | __________ |
| Date | __________ |
| Manual screen-reader + keyboard checks performed | ____ (list the items above that were executed) |
| Overall result | ____ (all pass / failures listed below) |
| Failures / required changes | ___ |

**Statement:** "I have performed the manual screen-reader (NVDA / VoiceOver) and
keyboard-only checks above on the ASTRA web review flow and confirm WCAG 2.1 AA
conformance for the human-only criteria / request the following changes: ___"

*Reference: `PHASE2_WCAG_AUDIT.md` §5 (automated coverage boundary) and §9
(sign-off block); parent §8.6 (UI E2E and accessibility scenarios).*