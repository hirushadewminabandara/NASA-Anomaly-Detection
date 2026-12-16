# Phase 2 Option C — OIDC + Real Session/CSRF for Web: Scope & Design Decisions

**Status:** implemented
**Date:** 2026-12-16
**Scope:** `services/web/` (BFF auth/OIDC/session/CSRF, frontend login/CSRF,
E2E mock-IdP flow) per the task's F3 write targets. Every other sibling and
root doc is read-only.
**Related:** `ASTRA_Implementation_Architecture.md` §2.7 (review-session
sequence), §5.1 (transport/security), §5.2 (endpoint catalog + roles), §5.3
(review-action contract), §11.1 (users/roles), §11.4 (BFF architecture),
§12.1 (identity/access/web defenses).

---

## D1 — Auth modes

`AUTH_MODE = oidc | dev`, **default `oidc`**. Dev mode is explicit and is
**refused at startup when `NODE_ENV=production`** (loadConfig throws — no
silent downgrade). In oidc mode any `X-Dev-User` / `DEV_USER` stub is
**ignored** (the header is no longer read at all; it is also dropped from
the CORS allowlist). The legacy per-request dev stub (fixed `reviewer`
role, `services/web/TODO.md` note 28) is replaced by real sessions.

## D2 — OIDC provider configuration (server-side only)

Environment-driven, never exposed to the browser: `OIDC_ISSUER` (supports
`/.well-known/openid-configuration` discovery), `OIDC_CLIENT_ID`,
`OIDC_CLIENT_SECRET` (confidential client; server-only),
`OIDC_REDIRECT_URI` (default
`http://localhost:4000/api/v1/auth/callback`), `OIDC_SCOPES` (default
`openid profile email`), `OIDC_ROLE_CLAIM` (default `roles`),
`OIDC_ROLE_MAPPING_JSON` (claim value → app role). In oidc mode a missing
issuer/client id is a startup error (fail fast, E2). Tests override the
endpoint via a local mock IdP URL (D7). **No new npm dependencies** — the
OIDC client uses Node built-ins only (`node:crypto` for PKCE/JWKS/JWT
verification, global `fetch` for discovery/token/JWKS).

## D3 — Session and CSRF

- **Authorization Code + PKCE (S256)** + `state` + `nonce`, generated per
  login attempt and stored server-side with a short TTL
  (`LOGIN_STATE_TTL_S`, default 600 s).
- **Token exchange is server-side** at the token endpoint
  (`client_secret` never reaches the browser).
- **ID-token validation:** issuer, audience, `exp`/`iat`, `nonce`, and
  signature via JWKS (fetched + cached; signature verified with
  `node:crypto.createPublicKey({format:"jwk"})` + `crypto.verify`
  RS256). Failures → 401 problem+json, no session cookie.
- **Opaque server-side session** (in-memory `Map` with TTL,
  `SESSION_TTL_HOURS` default 8; persistence deferred to TODO). Cookie
  `astra_session`: `HttpOnly`, `SameSite=Lax`, `Secure` when
  `NODE_ENV=production`, `Path=/`.
- **Per-session CSRF token** (synchronizer pattern) returned by
  `GET /api/v1/auth/session`; required as `X-CSRF-Token` on
  state-changing authenticated endpoints (review-actions, logout).
  Missing/mismatch → **403 application/problem+json**. CSRF is enforced
  in **both** auth modes (D6) so tests prove the real path.
- CORS: `credentials: true` with the exact origin allowlist (never
  wildcard credentials, §12.1); `X-CSRF-Token` added to the allowed
  headers. The frontend (localhost:3000) and BFF (localhost:4000) are
  same-site (same host), so `SameSite=Lax` cookies are sent on the
  frontend's credentialed XHR; a production split-domain deployment
  would need `SameSite=None; Secure` (recorded in TODO).

## D4 — Role mapping (parent §11.1)

Claims/groups map to the app roles **operator, reviewer, pi_admin,
read_only**. Heuristic (documented, configurable via
`OIDC_ROLE_MAPPING_JSON`): a claim value that matches an app role name is
used directly; the parent's `reader` role maps to `read_only`; otherwise
the value is looked up in the mapping JSON. **If no recognized role claim
is present → `read_only` (fail closed), never silently reviewer.**
Review-actions require **reviewer or pi_admin** (§5.2); read_only/operator
POSTing a review action → 403. The engine enforces roles independently of
the frontend (§12.1).

## D5 — Endpoints (BFF)

| Endpoint | Method | Behavior |
|---|---|---|
| `/api/v1/auth/login` | GET | oidc: 302 to the IdP authorize URL (response_mode=query, code_challenge=S256, state, nonce, scopes, redirect_uri). dev: 404 problem (dev uses the dev-login endpoint). |
| `/api/v1/auth/callback` | GET | validate state/nonce (single-use, TTL), exchange code server-side, verify ID token, create session, set cookie, 302 to `POST_LOGIN_PATH` (default `http://localhost:3000/candidates`). Failure → 401/400 problem+json, no cookie. |
| `/api/v1/auth/session` | GET | 200 `{subject, email?, name?, roles, csrf_token, expires_at}` or 401. |
| `/api/v1/auth/logout` | POST | requires session + CSRF; destroys session, clears cookie; 204. |
| `/api/v1/auth/dev-login` | POST | dev mode only (404 in oidc); mints a dev session (`{user?, role?}` → subject `dev:<user>`, roles `[role]`); returns the session payload + cookie. |

Existing routes: **all `/api/v1/candidates*` require a valid session**
(401 otherwise); `POST /api/v1/candidates/:id/review-actions` requires
session + reviewer/pi_admin + valid CSRF, with the **existing If-Match /
Idempotency-Key / 409-stale semantics unchanged** (§5.3). The legacy
`GET /api/v1/session` actor echo is kept but now session-gated.

## D6 — Dev mode

Explicit `AUTH_MODE=*** refuses to start in production.
`POST /api/v1/auth/dev-login` mints a real session (cookie + CSRF token)
without an IdP — the role is requestable (`{role}`) so tests exercise the
reviewer path and the read_only/operator denial path. Spoofed role
elevation headers are **not** accepted in either mode (the actor comes
only from the session). CSRF is enforced in dev mode too (D3), so the
test path is the real path.

## D7 — Offline test strategy

- **BFF unit tests:** a local mock OIDC provider (Node `http` server in
  `tests/helpers/mockIdp.ts`) serving the discovery doc, JWKS,
  `/authorize` (auto-redirect with a code, recording the PKCE challenge +
  nonce), and `/token` (verifies the code_verifier against the recorded
  challenge, then returns an ID token signed with an **ephemeral RSA
  keypair generated in-test**). No real network at test time.
- **Existing BFF tests** run with `AUTH_MODE=*** (a vitest setup file);
  state-changing calls carry a dev session + CSRF header (disclosed
  updates; assertions preserved, none weakened).
- **E2E:** the mock IdP runs as a third `webServer` entry
  (`e2e/mock-idp/server.mjs`, fixed port 4100) alongside the BFF (oidc
  mode pointed at the mock) and the frontend; Playwright follows the
  redirect to the mock IdP (auto-approve) → callback → session cookie →
  candidate list → review action with CSRF → state change visible.
- **Port cleanup:** stale `node` holding :4000/:3000/:4100 breaks
  Playwright `webServer`; the runbook (README) documents checking and
  stopping stale processes before E2E runs.

---

## Disclosed changes to existing tests (no assertion weakened)

- `bff/tests/auth.test.ts` — rewritten for the session model (the old
  per-request `X-Dev-User` stub is replaced by dev-login sessions; the
  audit-trail assertion is preserved via a dev session for `bob`).
- `bff/tests/candidates.test.ts` / `reviewActions.test.ts` — injects now
  carry a dev-session cookie; POSTs carry `X-CSRF-Token` (CSRF enforced
  in both modes). New tests added: 401 without session, 403 without
  CSRF, 403 wrong role, review-action 201 regression with
  session+CSRF+If-Match+Idempotency-Key.
- `frontend/tests/*` — fetch stubs extended for the session endpoint;
  ReviewActionBar tests assert the CSRF header + role guard + 401/403
  handling.
- `e2e/smoke.spec.ts` — adds the mock-IdP login step before the existing
  list → detail → confirm flow (assertions preserved).

## Deferred (TODO)

Persistent session store (Redis/DB), refresh tokens, MFA at the IdP, real
IdP deployment + redirect-URI registration, `SameSite=None` for split-domain
production, rate limiting on auth endpoints (§12.1), Origin/Fetch-Site
checks beyond CORS (§12.1 — CORS allowlist is in place; Origin checks
deferred with the rate-limiting work).
