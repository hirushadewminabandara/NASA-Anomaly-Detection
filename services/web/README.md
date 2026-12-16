# ASTRA Phase 1 web application (scaffold)

Mock-data-driven Phase 1 web UI for ASTRA candidate review: a **Next.js
(App Router) frontend** + a **Fastify BFF**, per the task package
`pasted_content_2026-12-16_00-19-54` and the authoritative specs
(`ASTRA_Implementation_Architecture.md` sections 2.1/4.5/5.2/11,
`PHASE1_SPECIFICATION.md` sections 4.2/5/7).

All data is mock data (5 deterministic candidate records). There is no real
OIDC, no SSE, no persistence, and no wiring to the Python services yet -
see `TODO.md` for the full categorized ledger (10 real parent-schema gaps,
18 deferred scope notes, 0 invented-field workarounds).

## Layout

```
services/web/
  package.json          workspace root (npm workspaces: bff, frontend, e2e)
  .env.example          all config knobs (task R14)
  .gitignore            local to services/web (root .gitignore is frozen)
  bff/                  Fastify backend-for-frontend (TypeScript, ESM)
    src/server.ts       app factory (buildApp) + entry point
    src/config.ts       env-driven config (BFF_PORT, DEV_USER, ...)
    src/auth.ts         dev-mode auth stub (X-Dev-User / DEV_USER)
    src/types.ts        shared types (type-only; frontend re-exports)
    src/schemas/        zod schemas (candidate record, review body)
    src/lib/problem.ts  application/problem+json helpers (parent 5.1)
    src/mock/store.ts   in-memory store (fresh per process; test isolation)
    src/mock/cutouts.ts deterministic 64x64 SVG cutout generator
    src/routes/         candidates, reviewActions, mockCutouts
    src/mock/           candidates.json + crossmatch/ lightcurves/ catalog_matches/
    tests/              vitest + fastify.inject (no listener, no network)
  frontend/             Next.js app (App Router, MUI, TanStack Query, Recharts)
    app/                layout, /, /candidates, /candidates/[candidateId]
    components/         CandidateList, CandidateDetail, CutoutTriplet,
                        LightCurveChart, CatalogMatchTable, ScoreExplanation,
                        ProvenanceTimeline, ReviewActionBar
    lib/api.ts          BFF fetch wrappers (NEXT_PUBLIC_BFF_URL)
    lib/types.ts        re-export of bff/src/types (task R11)
    tests/              vitest + jsdom + @testing-library/react
  e2e/                  Playwright (chromium; webServer starts both servers)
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
| `DEV_USER` | `dev-reviewer` | BFF | dev auth stub default user |
| `CORS_ORIGINS` | `http://localhost:3000` | BFF | exact CORS allowlist (comma-separated) |
| `MOCK_DATA_DIR` | `src/mock` | BFF | mock data directory (relative to `bff/`) |
| `NEXT_PUBLIC_BFF_URL` | `http://localhost:4000` | frontend | BFF base URL for the browser |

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

### `GET /api/v1/session` (dev-only)

Echoes the resolved dev actor. Not part of the Phase 1 spec 5 UI route
set; it exists so the auth stub is testable (see TODO.md deferred notes).

## Dev auth stub (task R9)

There is no real OIDC. The BFF reads the `X-Dev-User` request header, or
falls back to `DEV_USER` (default `dev-reviewer`), and sets
`actor = {subject: "dev:<user>", role: "reviewer"}` on every request.

To act as a different dev user: send `X-Dev-User: <name>` on any request
(or change `DEV_USER` in the environment). The audit trail records the
actor (`review.last_action.actor`). Real OIDC (Authorization Code + PKCE,
HttpOnly sessions, CSRF, RBAC) is deferred - TODO.md note 11.

## Testing policy (task R12, R13)

- **BFF**: vitest + `fastify.inject()` - no HTTP listener, no network. A
  fresh store per app instance keeps tests isolated.
- **Frontend**: vitest + jsdom + @testing-library/react; `fetch` is stubbed
  per test.
- **E2E**: one Playwright smoke test (list -> detail -> confirm -> state
  change on detail and list). `playwright.config.ts` starts both servers
  via `webServer` entries with `reuseExistingServer: false`, so every run
  gets fresh in-memory state.
- No test touches the network or external services (mock data only).

## Notes

- The BFF keeps all state in memory: restarting it resets review mutations
  and the idempotency cache (by design for the scaffold; TODO.md note 27).
- Feedback colors follow the standing rule: emerald = success, amber =
  info, rose = error, indigo = loading/primary, orange = warning. Every
  action renders a visible banner or spinner - no silent failures.
- `anomaly_score` is ranking-only; `real_probability` is the sole
  calibrated probability (parent 6.1). The scores panel says so on screen.
