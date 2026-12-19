# PHASE2_WEB_WIRING_SCOPE.md - web UI live wiring (Approach A)

Status: implemented this session. Scope: the two BFF data-plane seams that let
the web UI read real pipeline output and persist review decisions, without a
Node-Python IPC layer and without touching the persistence service. **Mock
stays the default**, so the existing suite is green unmodified.

## D1 - Approach A chosen (over Approach B)

**Decision:** wire the BFF with (1) a candidate **file source** and (2) an
append-only **JSONL review journal**. Approach B (review writes landing in the
persistence service's SQLite `reviews` table via a Node->Python subprocess
bridge) is **deferred**.

**Rationale:** Approach A proves the end-to-end wiring honestly (real
integration output -> UI; a review action persisted to a durable file) without
doubling the surface: no `child_process` IPC, no async wrapping, no
cross-process error handling, and `services/persistence` stays read-only for
this tract. Approach B is strictly deeper (CAS + SQLite) and is the right
follow-up if durable multi-writer review state is ever required; it is
recorded as deferred (D6), not skipped silently.

## D2 - CandidateSource (file source)

- `bff/src/sources/types.ts` defines `CandidateSource` = the surface the
  candidate list/detail + cutout routes already read off the store (`get`,
  `listAll`, `matches`, `lightcurves`, `crossmatchResults`, `idempotency`,
  `applyReviewAction`). `MockStore` satisfies it **structurally**, so widening
  the route signatures from `MockStore` to `CandidateSource` changes **no
  route body** - the lowest-risk way to inject a second source.
- `mockSource(store)` returns the store as a `CandidateSource` (the mock
  default; behavior unchanged by construction).
- `fileSource(path)` (`FileCandidateStore`) reads a JSON file (an array of
  section-4.5 records, or a single record), validates **every** record through
  the **same** zod schema the mock store uses (`schemas/candidate.ts`), and
  fails loudly at startup on a malformed record or unreadable file (never a
  silent empty list). The integration output carries candidate records only,
  so `matches` / `lightcurves` / `crossmatchResults` serve empty in file mode
  (the per-candidate companion datasets are mock fixtures).

## D3 - Config + guards

New env keys (config.ts, `.env.example`): `CANDIDATE_SOURCE` (`mock`|`file`,
default `mock`), `CANDIDATE_FILE_PATH`, `REVIEW_JOURNAL_PATH`. Fail-fast:
`CANDIDATE_SOURCE=file` **requires** `CANDIDATE_FILE_PATH` - a startup error
otherwise in any environment, which also means file mode is refused under
`NODE_ENV=production` without the path. `REVIEW_JOURNAL_PATH` unset -> the
in-memory mock journal (existing behavior).

## D4 - ReviewJournal (JSONL) + contract preservation

`ReviewJournal` = `findByIdemKey(actor, key)` + `append(entry)`.
`mockReviewJournal` wraps the store's in-memory idempotency Map (today's exact
behavior). `jsonlReviewJournal(path)` appends one immutable JSON line per
committed action and answers idempotency by scanning for a matching
`(actor, key)` line. The review-action **contract is unchanged**: the route's
9-step validation order, If-Match / Idempotency-Key / CSRF, and the
201/400/404/409/422 semantics are identical - only the write target is
injected. An untouched journal has no file at all (created lazily on the first
append); idempotency scope stays `(actor subject, Idempotency-Key)`.

## D5 - Tests (mock default preserved)

bff **52 -> 68** (new: `fileSource.test.ts` 5, `reviewJournal.test.ts` 7,
`config.test.ts` 4); frontend **24** unchanged; e2e **4** unchanged. No
existing test was modified or weakened; the mock path is byte-identical (the
52 pre-existing bff tests pass unedited).

## D6 - What is deferred (recorded, not skipped silently)

- **Approach B** - persistence-service SQLite review writes with CAS. The
  deeper write path; `services/persistence` is untouched by this tract.
- **Report / export wiring** (discovery report, PDF/VOEvent export from live
  candidates).
- **SSE live updates** (web TODO note 12) and **multi-instance-safe
  idempotency** (the JSONL journal is a per-BFF file, web TODO note 27).
- **OIDC / session / CSRF** are unchanged (Phase 2 Option C stands).

## D7 - Helper + how to run

`scripts/build_candidate_json.mjs` runs the integration harness
(`services/integration`, fixture-driven, **no network**), extracts the
assembled `candidate` record from the bundle, and writes
`out/candidate_integrated.json` (push-excluded ephemera). Then:

```bash
cd services/web
node scripts/build_candidate_json.mjs
CANDIDATE_SOURCE=file \
CANDIDATE_FILE_PATH=out/candidate_integrated.json \
REVIEW_JOURNAL_PATH=.local/review_actions.jsonl \
npm run dev -w bff
```

`.local/` is gitignored (root .gitignore); `out/` is push-excluded ephemera.
The mock default needs none of this - `npm run dev` behaves exactly as before.