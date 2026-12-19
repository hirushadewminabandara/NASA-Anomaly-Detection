# services/web - TODO ledger

E2 policy: every field the parent architecture (ASTRA_Implementation_Architecture.md,
PHASE1_SPECIFICATION.md) does not define but this scaffold needs is recorded here,
categorized, and carried in an explicitly marked location - never guessed into a
parent schema block. Categories: **real parent-schema gap** | **deferred scope note** |
**invented-field workaround**.

Status: 10 real parent-schema gaps, 18 deferred scope notes, **0 invented-field
workarounds**.

## Real parent-schema gaps

1. **`priority_inputs` (C/R/U/F/E) has no parent 4.5 field.** Task R4 and the
   ScoreExplanation panel require it. Carried in `extension.priority_inputs` with
   field names identical to `services/triage/src/triage/models.py::PriorityInputs`
   (`class_utility`, `rarity`, `urgency`, `feasibility`, `evidence_quality`). The
   same gap is recorded service-side (triage TODO item 1, anomaly README).
2. **`queue_tier` has no parent 4.5 field.** Triage output (P0-P3, boundaries
   0.85/0.70/0.50) is carried in `extension.queue_tier`.
3. **`config_hash` has no parent 4.5 field.** Task R1 requires it in the
   provenance display; the 4.5 provenance block does not define it. Carried in
   `extension.config_hash`.
4. **`evidence_state` inside the crossmatch block.** Task R4 lists it among the
   crossmatch output fields; the 4.5 crossmatch block does not define it. Present
   as `candidate.crossmatch.evidence_state` (crossmatch module contract) and as
   top-level `candidate.evidence_state` (Phase 1 spec 4.2 + triage convention).
   The two values are always identical in the mock data.
5. **`candidate_id` format tension.** Parent 5.3 `ReviewActionResult.candidate_id`
   is `format: uuid`; the task prescribes mock ids `candidate_1`..`candidate_5`
   (mock file naming + E2E click target). The scaffold uses the task's string ids;
   integration must reconcile (UUIDv7 candidate ids, or designation lookup).
6. **List response shape.** Task R1 says `{items, next_cursor, total}`; parent 5.3
   `CandidateListResponse` says `{data, page{next_cursor, limit, filter_hash}}`.
   The BFF emits the union (both key sets) until the parent doc reconciles. See
   `CandidateListResponse` in `bff/src/types.ts`.
7. **Review-action 201 shape.** Task R1 says `{candidate, new_etag,
   audit_event_id}`; parent 5.3 `ReviewActionResult` says `{action_id,
   candidate_id, state, entity_version, evidence_hash, audit_event_id}`. The BFF
   emits the superset of both.
8. **ReviewActionRequest body fields + CSRF.** Parent 5.3 requires `entity_version`
   and `evidence_hash` in the request body; Phase 1 spec 5 / parent 12.1 also
   require a CSRF token. Task R1's body is `{action, rationale}` + headers. The
   scaffold accepts the parent body fields as optional and validates them against
   current state when present (409 `STALE_VERSION` / `STALE_EVIDENCE`);
   ~~CSRF is NOT enforced (dev scaffold has no real sessions - see deferred
   note 11).~~ RESOLVED in Option C: a per-session synchronizer token is
   required as `X-CSRF-Token` on state-changing endpoints in BOTH auth
   modes; missing/mismatch -> 403 problem+json (PHASE2_OIDC_SCOPE.md D3).
9. **Anomaly conformal set (REAL/ARTIFACT) has no 4.5 home.** The 4.5
   `provisional_classification.conformal_set` carries class labels; the anomaly
   module's binary conformal set is recorded service-side (anomaly TODO) and is
   not part of the candidate record. Mocks carry the 4.5 class-label set only.
10. **`sort` parameter values are not enumerated by the parent.** 5.2 / Phase 1
    spec 5 list `sort` but not the allowed fields. The scaffold accepts
    `{priority, created_at, anomaly_score, real_probability, candidate_id}`
    (default: priority DESC, stable tie-break candidate_id ASC per 5.1). A future
    parent revision should pin the set.

## Deferred scope notes (explicitly out of Phase 1 scope per the task)

11. **~~Real OIDC~~** RESOLVED in Option C (Authorization Code + PKCE S256,
    HttpOnly SameSite=Lax sessions, per-session CSRF tokens, RBAC
    operator/reviewer/pi_admin/read_only with fail-closed claim mapping per
    11.1/12.1). See PHASE2_OIDC_SCOPE.md D1-D7 and README "Auth: OIDC +
    sessions + CSRF". Remaining deferrals: notes 29-34.
12. **SSE live updates.** The candidate list is not live-updating; review
    mutations invalidate + refetch the affected queries (task R10).
13. **Review queue screen, saved searches, bulk actions** (11.2/11.4).
14. **Discovery report editor / PDF export / registry submission** (11.2).
15. **Naming / designation tool** (11.2).
16. **Admin console / audit log viewer** (11.2).
17. **Sky viewer / Aladin Lite** (2.1/11.4). Cutouts are simulated SVG endpoints
    (task R6), not real FITS rendering.
18. **Exoplanet detail** (phase-folded light curve, BLS periodogram, centroid
    shift) (11.2).
19. **Live wiring to the Python services** (ingest/crossmatch/triage/anomaly/
    diffextract). ~~Mock data only; the integration harness is a later phase.~~
    PARTIALLY ADDRESSED by Approach A (`PHASE2_WEB_WIRING_SCOPE.md`):
    `CANDIDATE_SOURCE=file` serves candidates from the integration harness
    output (produced by `scripts/build_candidate_json.mjs`), so the UI reads
    real pipeline output, and `REVIEW_JOURNAL_PATH` persists review actions.
    Still deferred: live per-service calls / the persistence write path
    (Approach B) + report/export wiring. Mock remains the default.
20. **Zustand** for stretch/filter/layout state (11.4). Filter state is
    component-local `useState` for now.
21. **LTTB downsampling** for light curves above ~5k points (11.4). Mock curves
    are 48 points.
22. **Full caching policy** (11.4: private/no-store matrix, CDN edge caching,
    stale-while-revalidate). The BFF sets `cache-control: no-store` on every
    response; the rest is deferred.
23. **~~Accessibility audit beyond the scaffold~~** RESOLVED in Tract 3
    (automated scope). Phase 1 spec 6 required axe-clean + WCAG AA; an
    axe-core WCAG 2.1 AA audit now runs in the web suite — jest-axe component
    audits (9 components) + @axe-core/playwright page audits (list / detail /
    signed-out), tags wcag2a/wcag2aa/wcag21aa, zero violations after fixing 7
    unnamed progressbars (aria-hidden where redundant with adjacent text,
    aria-label where the spinner is sole content) and lightening the primary
    token #6366f1 to #818cf8 for AA 4.5:1 contrast. See PHASE2_WCAG_AUDIT.md.
    STILL HUMAN-ONLY (deferred, never automated): screen-reader user test
    (NVDA/VoiceOver/JAWS), keyboard-only review flow, cognitive / plain-language
    checks, 200% zoom reflow, motion / timing — PHASE2_WCAG_AUDIT.md §5 + §9
    sign-off block. The scaffold's semantic tables, labeled controls, and
    text status labels (never color-only) are retained.
24. **`lint` is `tsc --noEmit`** (strict typecheck). ESLint + typescript-eslint
    + react-hooks/a11y plugins are deferred; the task requires the script to
    exist and pass, and typecheck is the static gate that does.
25. **Recharts instead of Plotly.** Parent 2.1 lists Plotly/D3; task R7 allows
    "Plotly (or Recharts)". The scaffold uses Recharts (lighter, React-native,
    stable under jsdom). D3/Aladin arrive with the sky viewer (note 17).
26. **Mock data is deterministic synthetic data** (seeded: positions, HEALPix
    nside-64 ring ipix, evidence hashes, light curves). `provisional_classification`
    is abstained/UNKNOWN because the Phase 1 provisional classifier is not
    implemented (PHASE1_SPEC Appendix A).
27. **Idempotency cache is per-process in-memory** (task R3: "within the same
    in-memory map for the session"). PARTIALLY ADDRESSED by Approach A
    (`PHASE2_WEB_WIRING_SCOPE.md`): `REVIEW_JOURNAL_PATH` persists each
    committed review action to an append-only JSONL journal, giving durable
    idempotency keys (5.1) that survive a BFF restart. Still deferred:
    multi-instance-safe replay (the journal is a per-BFF file, not a shared
    store) and a production persistence layer (Approach B / Redis-DB).
28. **~~Dev actor role is fixed to `reviewer`.~~** RESOLVED (Phase 2 Option
    C): role-based denial is now real. OIDC claims map to
    operator/reviewer/pi_admin/read_only (fail closed to read_only), and
    review-actions require reviewer/pi_admin (403 otherwise). See
    PHASE2_OIDC_SCOPE.md D4.
29. **Session store is in-memory** (Phase 2 Option C): sessions die with the
    BFF process. Production needs a persistent store (Redis/DB) +
    multi-instance session sharing.
30. **Refresh tokens / silent re-auth** deferred: sessions are opaque and
    TTL-bounded (SESSION_TTL_HOURS); there is no refresh-token flow yet.
31. **MFA** is the IdP's responsibility (parent 11.1/12.1); the BFF does not
    implement a second factor.
32. **Real IdP deployment** + exact redirect-URI registration + JWKS
    rotation handling are deployment tasks (the E2E mock IdP is
    offline-only, ephemeral keypair).
33. **Split-domain production cookies**: SameSite=Lax works for same-site
    localhost (dev); a split-domain production deployment needs
    SameSite=None + Secure (PHASE2_OIDC_SCOPE.md D3).
34. **Auth rate limiting** (parent 12.1) + Origin/Fetch-Site checks beyond
    the CORS exact-origin allowlist are deferred.

## Invented-field workarounds

None. Every field not defined by parent 4.5/5.x is carried in an explicitly
marked location (`extension` block, documented response union) and is listed
above as a real parent-schema gap. Nothing was silently invented inside a
parent schema block.
