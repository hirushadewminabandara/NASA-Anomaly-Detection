# ASTRA Phase 1 web application (scaffold)

Mock-data-driven Phase 1 web UI for ASTRA candidate review: a **Next.js
(App Router) frontend** + a **Fastify BFF**, per the task package
`pasted_content_2026-12-16_00-19-54` and the authoritative specs
(`ASTRA_Implementation_Architecture.md` sections 2.1/4.5/5.2/11,
`PHASE1_SPECIFICATION.md` sections 4.2/5/7).

The default data path is mock (5 deterministic candidate records); auth is
real (OIDC + sessions + CSRF, Phase 2 Option C - see below). **Approach A
live wiring** (`PHASE2_WEB_WIRING_SCOPE.md`) adds two optional, off-by-default
data-plane seams: `CANDIDATE_SOURCE=file` serves candidates from the
integration harness output, and `REVIEW_JOURNAL_PATH` persists review actions
to an append-only JSONL journal. There is still no SSE and no full persistence
layer (Approach B is deferred) - see `TODO.md` for the full categorized ledger
(10 real parent-schema gaps, 18 deferred scope notes, 0 invented-field
workarounds).

## Layout

```
services/web/
  package.json          workspace root (npm workspaces: bff, frontend, e2e)
  .env.example          all config knobs (task R14)
  .gitignore            local to services/web (root .gitignore is frozen)
  bff/                  Fastify backend-for-frontend (TypeScript, ESM)
    src/server.ts       app factory (buildApp) + entry point
    src/config.ts       env-driven config (AUTH_MODE, OIDC_*, SESSION_*, ...)
    src/auth.ts         session auth + CSRF hook (oidc/dev modes)
    src/oidc/client.ts  OIDC client (discovery, PKCE, token exchange, JWKS verify)
    src/roles.ts        OIDC claim -> app role mapping (fail closed to read_only)
    src/session/store.ts in-memory session store + cookie helpers
    src/types.ts        shared types (type-only; frontend re-exports)
    src/schemas/        zod schemas (candidate record, review body)
    src/lib/problem.ts  application/problem+json helpers (parent 5.1)
    src/mock/store.ts   in-memory store (fresh per process; test isolation)
    src/mock/cutouts.ts deterministic 64x64 SVG cutout generator
    src/routes/         auth, candidates, reviewActions, mockCutouts
    src/mock/           candidates.json + crossmatch/ lightcurves/ catalog_matches/
    tests/              vitest + fastify.inject (no listener, no network)
  frontend/             Next.js app (App Router, MUI, TanStack Query, Recharts)
    app/                layout, /, /candidates, /candidates/[candidateId]
    components/         CandidateList, CandidateDetail, CutoutTriplet,
                        LightCurveChart, CatalogMatchTable, ScoreExplanation,
                        ProvenanceTimeline, ReviewActionBar, AuthBar
    lib/api.ts          BFF fetch wrappers (NEXT_PUBLIC_BFF_URL)
    lib/types.ts        re-export of bff/src/types (task R11)
    tests/              vitest + jsdom + @testing-library/react
  e2e/                  Playwright (chromium; webServer: mock IdP + BFF + frontend)
```

## Commands (from `services/web/`)

```bash
npm install            # installs all three workspaces
npm run dev            # starts BFF (:4000) + frontend (:3000) concurrently
npm run test           # BFF route tests + frontend component tests (vitest)
npm run test:e2e       # Playwright smoke test (starts its own servers)
npm run lint           # tsc --noEmit strict typecheck (bff + frontend)
```

One-time before the first E2E run: `npx playwright install chromium`
(downloads the browser binary; not needed for unit/route tests).

Single-workspace runs: `npm run dev -w bff`, `npm run dev -w frontend`,
`npm run test -w bff`, `npm run test -w frontend`, `npm run test:e2e -w e2e`.

## Configuration (task R14)

Everything is env-driven; see `.env.example`.

| Variable | Default | Used by | Meaning |
| --- | --- | --- | --- |
| `BFF_PORT` | `4000` | BFF | listener port |
| `BFF_HOST` | `127.0.0.1` | BFF | listener host |
| `DEV_USER` | `dev-reviewer` | BFF | default user for dev-login sessions (dev mode only; see `AUTH_MODE` below) |
| `CORS_ORIGINS` | `http://localhost:3000` | BFF | exact CORS allowlist (comma-separated) |
| `MOCK_DATA_DIR` | `src/mock` | BFF | mock data directory (relative to `bff/`) |
| `CANDIDATE_SOURCE` | `mock` | BFF | candidate data plane (Approach A): `mock` (in-memory store) or `file` (JSON file) |
| `CANDIDATE_FILE_PATH` | - | BFF | candidate JSON file; **required** when `CANDIDATE_SOURCE=file` (fail-fast; refused in production without it) |
| `REVIEW_JOURNAL_PATH` | - | BFF | append-only JSONL review journal (Approach A); unset = in-memory mock journal |
| `NEXT_PUBLIC_BFF_URL` | `http://localhost:4000` | frontend | BFF base URL for the browser |
| `AUTH_MODE` | `oidc` | BFF | auth mode: `oidc` (Authorization Code + PKCE vs the IdP) or `dev` (explicit; refused in production) |
| `OIDC_ISSUER` | - | BFF | IdP base URL (discovery); required in oidc mode |
| `OIDC_CLIENT_ID` | - | BFF | confidential client id; required in oidc mode |
| `OIDC_CLIENT_SECRET` | - | BFF | client secret (server-side only; never sent to the browser) |
| `OIDC_REDIRECT_URI` | `http://localhost:4000/api/v1/auth/callback` | BFF | registered redirect URI |
| `OIDC_SCOPES` | `openid profile email` | BFF | requested scopes |
| `OIDC_ROLE_CLAIM` | `roles` | BFF | claim holding role/group values |
| `OIDC_ROLE_MAPPING_JSON` | `{}` | BFF | claim value -> app role mapping (JSON object) |
| `SESSION_TTL_HOURS` | `8` | BFF | session lifetime |
| `SESSION_COOKIE_NAME` | `astra_session` | BFF | session cookie name |
| `SESSION_COOKIE_SECURE` | auto | BFF | Secure cookie flag (defaults on in production) |
| `POST_LOGIN_PATH` | `http://localhost:3000/candidates` | BFF | post-login redirect target |
| `LOGIN_STATE_TTL_S` | `600` | BFF | login state (PKCE verifier + nonce) TTL, seconds |

## Mock data layout (task R4, R7, R8)

```
bff/src/mock/
  candidates.json                    5 full candidate records (parent 4.5 shape
                                     + Phase 1 4.2 evidence fields + extension)
  crossmatch/candidate_N.json        CrossMatchResult contract shape per candidate
  lightcurves/candidate_N.json       48 seeded {time_mjd, flux_njy, flux_err_njy}
  catalog_matches/candidate_N.json   6 catalog rows per candidate (R8 shape)
```

The five candidates represent the five required states:

| id | status | notes |
| --- | --- | --- |
| `candidate_1` | `AUTO_CLOSED_KNOWN` | Gaia CONFIRMED match, known posterior 0.997 |
| `candidate_2` | `PENDING_REVIEW` | P0 anomaly (priority 0.91), no catalog match, transit-like dip in the light curve |
| `candidate_3` | `PENDING_REVIEW` | P3 low priority (priority 0.31) |
| `candidate_4` | `ARTIFACT_CLOSED` | real_probability 0.23 (< 0.5); cosmic-ray streak cutout |
| `candidate_5` | `EVIDENCE_STALE` | retry cap (3) reached; confirmation disabled in the UI |

Field names are the exact ones the real modules emit (crossmatch
`CoverageState`/`Hypothesis`/`IdentityTier`, triage `PriorityInputs`,
anomaly score semantics). Everything is deterministic and seeded; the BFF
validates every record against the zod schema at startup and fails loudly
on drift.

## API contract (BFF, mirrors parent 5.2 / Phase 1 spec 5)

All errors are `application/problem+json` with `type`, `title`, `status`,
`detail`, `instance`, `code`, `trace_id` (parent 5.1).

### `GET /api/v1/candidates`

Query: `status`, `survey`, `match_tier`, `min_score`, `from`, `to`, `sort`,
`after` (opaque cursor), `limit` (default 50, max 200). Response is the
union of the task and parent shapes: `{items, data, next_cursor, total,
page{next_cursor, limit, filter_hash}}`. Default order: priority DESC,
stable tie-break candidate_id ASC (5.1). A cursor issued for one filter
set is rejected (400 `CURSOR_FILTER_MISMATCH`) if reused with another.

### `GET /api/v1/candidates/:id`

Returns `{candidate, matches, crossmatch_result, lightcurve, cutouts}`
plus an `ETag: "<entity_version>"` header. 404 `CANDIDATE_NOT_FOUND` when
unknown. `cutouts` are relative SVG endpoint URIs.

### `POST /api/v1/candidates/:id/review-actions`

Required headers:

- `If-Match: "<entity_version>"` (quoted; 400 `MISSING_IF_MATCH` /
  `MALFORMED_IF_MATCH` otherwise)
- `Idempotency-Key: <uuid>` (400 `MISSING_IDEMPOTENCY_KEY` /
  `INVALID_IDEMPOTENCY_KEY` otherwise)

Body: `{action, rationale}` (task R1). The parent 5.3 fields
`entity_version` / `evidence_hash` are accepted as optional and validated
against current state when present.

| Condition | Status | Code |
| --- | --- | --- |
| committed | 201 | - (`{candidate, new_etag, audit_event_id, action_id, candidate_id, state, entity_version, evidence_hash}`) |
| rationale missing/blank | 400 | `MISSING_RATIONALE` |
| action not in the 5.3 enum | 400 | `INVALID_ACTION` |
| body shape wrong / malformed JSON | 422 | `INVALID_BODY` |
| rationale outside 10..10000 chars | 422 | `RATIONALE_LENGTH` |
| `RECLASSIFY` / `REQUEST_FOLLOWUP` | 422 | `PHASE1_UNSUPPORTED_ACTION` (Phase 1 spec 5) |
| unknown candidate | 404 | `CANDIDATE_NOT_FOUND` |
| stale `If-Match` or stale body fields | 409 | `STALE_VERSION` / `STALE_EVIDENCE` (body carries current candidate + ETag) |
| candidate not `PENDING_REVIEW` | 409 | `INVALID_TRANSITION` (body carries reason + current state) |
| same key, different body | 409 | `IDEMPOTENCY_CONFLICT` |

Idempotency (task R3): the cache key is `(actor subject, Idempotency-Key)`.
A retry with the same pair and a canonically-equal body replays the cached
201 verbatim; the key is scoped per actor. State transitions (task R5):
`PENDING_REVIEW --CONFIRM_UNIDENTIFIED--> CONFIRMED_UNIDENTIFIED`,
`PENDING_REVIEW --REJECT--> REJECTED`; every commit bumps `entity_version`
and advances the audit cursor.

### `GET /api/v1/candidates/:id/cutouts/:kind`

`kind` in `{science, reference, difference}` -> `text/svg+xml` (task R6):
a deterministic simulated 64x64 cutout (Gaussian source scaled by SNR;
cosmic-ray streak for artifact candidates; clean reference; positive
difference). No binary image assets exist anywhere in this package
(task AC7).

### `GET /api/v1/session` (legacy actor echo)

Echoes the resolved session actor (`{actor: {subject, roles, ...}}`). Kept
for backward compatibility; the canonical session endpoint is
`GET /api/v1/auth/session` (Phase 2 Option C). Requires a valid session
(401 otherwise).

## Auth: OIDC + sessions + CSRF (Phase 2 Option C)

The Phase 1 per-request `X-Dev-User` stub is **replaced** by real auth
(PHASE2_OIDC_SCOPE.md D1-D7):

- **OIDC Authorization Code + PKCE (S256)** against a configurable IdP.
  The BFF is a confidential client; discovery, the token exchange, and
  ID-token validation (issuer / audience / exp / iat / nonce / JWKS RS256
  signature) are all **server-side** - the `client_secret` never reaches
  the browser. `AUTH_MODE` defaults to `oidc`.
- **Sessions**: an opaque server-side session (in-memory TTL map, 8 h
  default) behind an `HttpOnly`, `SameSite=Lax`, `Secure`-in-production
  cookie (`astra_session`). `GET /api/v1/auth/session` returns
  `{subject, email?, name?, roles, csrf_token, expires_at}`.
- **CSRF**: a per-session synchronizer token, required as `X-CSRF-Token`
  on state-changing endpoints (review-actions, logout) in **both** auth
  modes; missing/mismatch -> 403 problem+json.
- **Roles** (parent 11.1): OIDC claims map to `operator` / `reviewer` /
  `pi_admin` / `read_only` (the IdP's `reader` maps to `read_only`;
  unrecognized claims **fail closed** to `read_only`). Review-actions
  require `reviewer` or `pi_admin` (403 otherwise); every
  `/api/v1/candidates*` route requires a session (401 otherwise).
- **Dev mode** (`AUTH_MODE=*** is explicit and **refused when
  `NODE_ENV=production`**. `POST /api/v1/auth/dev-login` mints a dev
  session (`{user?, role?}`) without an IdP. The `X-Dev-User` header is
  **ignored in both modes** - the actor comes only from the session.

Auth endpoints: `GET /api/v1/auth/login` (302 to the IdP),
`GET /api/v1/auth/callback`, `GET /api/v1/auth/session`,
`POST /api/v1/auth/logout`, `POST /api/v1/auth/dev-login` (dev only).
The audit trail records the session actor (`review.last_action.actor`).

## Testing policy (task R12, R13)

- **BFF**: vitest + `fastify.inject()` - no HTTP listener, no network. A
  fresh store per app instance keeps tests isolated.
- **Frontend**: vitest + jsdom + @testing-library/react; `fetch` is stubbed
  per test.
- **E2E**: one Playwright smoke test drives the full OIDC login (mock IdP
  auto-approve -> callback -> session cookie) then list -> detail ->
  confirm -> state change on detail and list. `playwright.config.ts`
  starts **three** servers via `webServer` entries (mock OIDC IdP on
  :4100, BFF in `oidc` mode on :4000, frontend on :3000) with
  `reuseExistingServer: false`, so every run gets fresh in-memory state.
- No test touches the real network or a real IdP (the mock OIDC provider
  uses an ephemeral in-test keypair; mock data only).
- **Runbook - stale-process cleanup**: a stale `node` holding :4000,
  :3000 or :4100 breaks `webServer` startup. Before an E2E run, find and
  stop stale listeners (PowerShell):
  `Get-NetTCPConnection -State Listen -LocalPort 4000,3000,4100 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }`

## Accessibility (Phase 2 Tract 3 — WCAG 2.1 AA)

The web app is audited against WCAG 2.1 AA with axe-core at two levels
(parent §11.d). Target tags: `wcag2a`, `wcag2aa`, `wcag21aa`; no rules are
disabled.

- **Component audits** (jest-axe + Vitest/jsdom): every component is rendered
  with representative props and asserted violation-free —
  `frontend/tests/axe-components.test.tsx` (runs under `npm run test`).
- **Page audits** (@axe-core/playwright + Playwright/Chromium): the live
  /candidates list, detail, and signed-out states are scanned after the shared
  mock-IdP login — `e2e/a11y.spec.ts` (`npx playwright test a11y.spec.ts`, or
  `npm run test:e2e -w e2e`).

Automated axe covers only ~30–40% of WCAG success criteria (Deque guidance);
screen-reader, keyboard-only, cognitive/plain-language, 200% zoom reflow and
motion/timing checks remain **human-only** and are not claimed as pass. jsdom
cannot compute color-contrast, so contrast is verified at page level only.
Full before/after numbers, the fixes applied, and the honest coverage boundary:
`PHASE2_WCAG_AUDIT.md` (repo root).

## Notes

- The BFF keeps candidate state in memory by default: restarting it resets
  review mutations and the idempotency cache (by design for the scaffold;
  TODO.md note 27). With Approach A's `REVIEW_JOURNAL_PATH` set, each
  committed review action is also appended to a durable JSONL journal, so the
  decision record survives a restart (PHASE2_WEB_WIRING_SCOPE.md D4).
- Feedback colors follow the standing rule: emerald = success, amber =
  info, rose = error, indigo = loading/primary, orange = warning. Every
  action renders a visible banner or spinner - no silent failures.
- `anomaly_score` is ranking-only; `real_probability` is the sole
  calibrated probability (parent 6.1). The scores panel says so on screen.
