# Registry Submission Runbook (TNS / ExoFOP / NASA Exoplanet Archive)

**Purpose.** The human-only procedure for submitting confirmed ASTRA discovery
candidates to external registries. This closes COMPLETION_STATUS §6 item 7.
**The reporting scaffold builds the submission payload and the reconciliation
state but NEVER submits** (by design — Tract 7 D11; parent §9.3 step 5). Actual
submission requires a human account holder and human approval for every
submission. References: parent §2.6 (human gate → discovery report sequence),
§9.2 (designation/collision rules), §9.3 (sign-off + state machine), §9.4
(export + registry reconciliation); `services/reporting/TODO.md` (deferred
scope: real registry submission, ExoFOP flat package).

**State machine (§9.3 / §2.9).** `DRAFT → APPROVED → SUBMITTING →
ACKNOWLEDGED | FAILED | UNKNOWN`. The `registry_submission.state` vocabulary in
`services/reporting` is `NOT_SUBMITTED` (the §4.6 example state) → `SUBMITTING`
→ `ACKNOWLEDGED` / `FAILED` / `UNKNOWN`. A timeout goes to `UNKNOWN` and is
reconciled **before any retry** — never a blind duplicate submission (§2.6, §9.4).

## 1. Account prerequisites

| Registry | Role | Prerequisite | Notes |
|---|---|---|---|
| **TNS** (Transient Name Server) | Official IAU mechanism for new astronomical transients; returns the AT designation (§9.2) | Registered TNS user account + creation credentials per observer | SN nomenclature follows authoritative classification, not the provisional ML label (§9.2) |
| **ExoFOP** | Eligible follow-up / community exoplanet submissions under account + publication policy (§9.2) | ExoFOP account + a valid **user data tag**; proprietary-period handling | ASTRA does **not** assume the Archive accepts arbitrary automated new-name submissions (§9.2) |
| **NASA Exoplanet Archive** | Read-side authority for confirmed-planet checks (§9.2) | Read access (no new-name submission assumed) | Used for collision / rediscovery checks, not necessarily for submission |

MPC processes apply to Solar-system reports (§9.2) — out of scope for this
runbook's exoplanet/transient focus but noted for completeness.

## 2. Payload generation (from `services/reporting` exports)

The reporting service produces the submission package; the human operator
uploads it. Package components (§9.4, `services/reporting/TODO.md`):

- **JSON:** schema-validated canonical UTF-8 JSON; all report fields + links to
  immutable products. (Scaffold writes `file://` URIs; production uses immutable
  object-store URIs — §4.1/§9.4.)
- **VOEvent 2.0:** `ivorn` uses a **registered/configured IVOA authority** (the
  scaffold's `ivo://astra.example.fixture` is a placeholder — register a real
  authority first), `role=test` until production approval, standard `Who`,
  `What`, `WhereWhen`, `How`, `Why`, `Citations` groups. VOEvent does not define
  transport or registry authorization (§9.4).
- **PDF:** server-side Playwright/Chromium rendering of the same package view
  (accessible text, figures, tables, hashes, audit QR/link). The PDF is a
  presentation, **not** the source of truth (§9.4).
- **Manifest:** content hashes of every artifact (the handoff point — Tract 7
  D11). ExoFOP additionally needs a **flat tar/zip + pipe-delimited descriptor**,
  valid user data tag, proprietary-period field, unique filenames, and the
  package manifest; run the documented **verify option** before upload (§9.4,
  TODO deferred scope).

**Naming / collision pre-check (§9.2):** the internal designation is
`ASTRA-YYYY-NNNNNN` (allocated transactionally; width is a minimum). The naming
tool checks internal uniqueness + configured TNS/NED/SIMBAD/NASA Exoplanet
Archive/ExoFOP/MPC records using current evidence. **The scaffold represents
these external collision checks with a fixture stub; live checks are deferred**
(`services/reporting/TODO.md`). Collisions return matches + posteriors; they are
never silently overwritten. Run the live collision check before submission.

## 3. Submission steps (per registry)

1. **Confirm the candidate** through the human gate (§2.6, §9.3 step 1–2):
   reviewer inspects raw evidence + hard-gate results + provenance, confirms with
   `If-Match` + idempotency key; `CONFIRMED_UNIDENTIFIED` records reviewer,
   role, time, entity version, evidence hash. For exoplanets the disposition is
   `PLANET_CANDIDATE` until an authoritative registry supports stronger wording.
2. **PI signs the exact package + evidence hashes** (§9.3 step 4). Submission
   re-reads the current candidate, confirmation, package, and approval in one
   transaction. Any edit creates a new package hash and invalidates earlier
   sign-off (§9.3 step 3).
3. **Select the registry + sandbox/production mode.** The external adapter runs
   in **sandbox by default**; production needs a separate `reporting:production`
   scope + current registry policy/version (§9.3 step 5).
4. **Submit the exact approved payload with a correlation ID** (§2.6). Generate
   and record the correlation ID **before** sending; it is the reconciliation
   key.
5. **TNS:** submit the transient report; on authoritative acknowledgement,
   store the returned **AT designation** + registry report ID (§2.6, §9.2).
6. **ExoFOP:** build the flat package + descriptor + data tag, run the verify
   option, upload; store the sanitized request, per-file/per-line response, and
   final acknowledgement (§9.4).
7. **NASA Exoplanet Archive:** read-side confirmed-planet check; record the
   result (no arbitrary automated new-name submission assumed — §9.2).

## 4. Correlation IDs

Every submission carries a unique correlation ID generated by ASTRA and recorded
in the WORM audit store with the request, response, receipt, and (if assigned)
designation (§2.6). The correlation ID is the primary reconciliation key on
timeout. Secondary reconciliation keys: internal designation, target / data-tag,
and filename (§9.4).

## 5. Reconciliation (UNKNOWN / FAILED / ACKNOWLEDGED)

On **timeout or ambiguous response** (§2.6, §9.4):

- State → `UNKNOWN`. **Never blind-duplicate-submit.**
- Query the target / data-tag / file inventory and the registry object history
  by correlation ID + internal designation.
- **If the exact package is present** → store its receipt, mark `ACKNOWLEDGED`.
- **If proven absent** → obtain **fresh approval** to retry (a new PI sign-off,
  because the package hash may have changed).
- **Otherwise** → remain `UNKNOWN` and alert an operator.

`FAILED` = the registry returned a definitive rejection; record the reason, do
not auto-retry. `ACKNOWLEDGED` = authoritative acknowledgement received; store
the registry report ID + designation (§2.6).

## 6. What is NEVER automated (human approval required)

- **Every submission** requires a human account holder + human approval
  (Tract 7 D11; §9.3 step 4–5). The scaffold never auto-submits.
- **PI sign-off** of the exact package + evidence hashes is a human act (§9.3).
- **Production scope** (`reporting:production`) + current registry policy/version
  must be granted explicitly (§9.3 step 5); sandbox is the default.
- **Retry after `UNKNOWN`** requires fresh approval (§9.4) — never automatic.
- **Live collision checks** against TNS/NED/SIMBAD/Archive/ExoFOP/MPC are
  deferred (fixture stub only) — a human must run + review them before
  submission (`services/reporting/TODO.md`).

## 7. Per-submission sign-off block

| Field | Value |
|---|---|
| Candidate / internal designation | __________ |
| Registry (TNS / ExoFOP / Archive) | __________ |
| Correlation ID | __________ |
| Package hash (signed by PI) | __________ |
| Evidence hash (signed by reviewer) | __________ |
| Mode (sandbox / production) | __________ |
| Submitter (account holder) | __________ (date: ____ ) |
| PI approver | __________ (date: ____ ) |
| Final state | ____ (ACKNOWLEDGED / FAILED / UNKNOWN) |
| Registry report ID / designation returned | __________ |
| Reconciliation notes (if UNKNOWN/FAILED) | ___ |

**Statement:** "I confirm this candidate was reviewed through the human gate,
the exact package + evidence hashes above were signed, the submission used the
correlation ID recorded here, and the final reconciliation state is recorded."

*Reference: parent §2.6, §9.2, §9.3, §9.4; `services/reporting/TODO.md`
(deferred scope: real registry submission, ExoFOP flat package, auditor-grade
signing); COMPLETION_STATUS.md §6 item 7.*