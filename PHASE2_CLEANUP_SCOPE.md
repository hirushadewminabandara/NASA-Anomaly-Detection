# Phase 2 Cleanup Scope — Tract 4 (crossmatch live-adapter refactor + BINARY2 boundary)

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Complete |
| Scope | services/crossmatch/** live adapters + TAP client; root README status |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / SHOULD per RFC 2119 |

## 1. Purpose

Tract 4 is the cleanup pass queued after the Option B live-catalog completion:
move the two PoC live adapters (`gaia_dr4_live`, `simbad_live`) onto the shared
`LiveQueryAdapterBase`, and disposition the deferred BINARY2 VOTable boundary.
This note records the design decisions. The frozen `PHASE2_LIVE_CATALOG_SCOPE.md`
is NOT edited; its two now-superseded lines are flagged in §4.

## 2. Refactor: gaia_dr4_live + simbad_live onto LiveQueryAdapterBase

PURE refactor - behavior identical, **zero test edits** (146 crossmatch tests
green: 60 fixture untouched + the live/all-catalog suites). The PoC assertions
still hold unchanged.

Moved onto the base (shared wiring + query template):

- token-bucket rate limiter, TTL cache, circuit breaker, ConcurrencyGuard;
- HTTP/TAP client construction + endpoint wiring;
- critical-event recording (401/403 auth failures);
- the `query()` template: cache -> rate limit -> single-flight TAP ->
  footprint/stale metadata checks -> required-column check -> row mapping ->
  radius filter -> state mapping -> cache;
- failure/metadata helpers (`_failed_result`, `_result`, `_footprint_status`,
  `_stale_snapshot`, `_check_required_columns`, `_within_radius`,
  `_floor_covariance`, `_required_float`, `as_float`).

Kept adapter-specific (subclass hooks / overrides):

- catalog key + `_REQUIRED_COLUMNS` + `_build_adql` (ADQL shape unchanged:
  gaia selects source_id/ra/dec/parallax/pm/phot_g_mean_mag/ref_epoch; simbad
  selects main_id/ra/dec/otype/main_type);
- `_row_to_match` (field mapping unchanged: gaia READS ref_epoch and keeps null
  pm/parallax null; simbad maps otype/main_type -> morphology);
- `_release()` overrides preserving the pre-base defaults - gaia `DR4`, simbad
  `simbad-live` (the base defaults to the catalog key);
- simbad `_stale_snapshot()` override: SIMBAD keeps its own
  `X-SIMBAD-Snapshot-Date` header contract (the base's generic contract is
  `x-snapshot-date`), same age policy + message.

Behavior-identical notes (disclosed):

- The base template passes the raw response to `_failed_result` on schema-drift
  and stale-snapshot failures, so `response_sha256` is now populated on those
  paths (previously `""`). No test asserts `response_sha256` on failure; this
  aligns gaia/simbad with the 4 completion-session adapters, which already
  behaved this way.
- The base `_check_required_columns` message uses the catalog key ("gaia_dr4
  response row ..."), replacing the adapter-local "gaia response row ...";
  simbad's message gains the "parent 3.2" suffix. The tests assert the
  "required columns" substring, which holds.
- The module-local `SchemaDriftError` / `_as_float` were removed (superseded by
  `crossmatch.live.base.SchemaDriftError` / `as_float`). No importer existed
  (verified by grep); `SchemaDriftError` remains exported from
  `crossmatch.live.base` and `crossmatch.live`.
- `build_live_adapter` (live/__init__.py) is unchanged: the class names and
  constructor signature are preserved (the base `__init__` matches the
  `config, catalog_cfg, *, clock/wall_clock/sleep/http/tap` injection).

## 3. BINARY2 VOTable — decision: option B (documented boundary)

The TAP client parses TABLEDATA only (stdlib `xml.etree`). A full IVOA VOTable
1.4 BINARY2 decoder is non-trivial (field types, null sentinels, big-endian
ordering, string/array encodings) and `tap_client.py` is deliberately
stdlib-only; adding astropy/pyvo solely for BINARY2 would be a heavy dep for a
deferred path. Decision: document the boundary, but make the failure explicit.

Change: `parse_votable` now raises `TapError` on a BINARY2/BINARY data block.
Previously it silently skipped non-TABLEDATA blocks and returned zero rows,
which would have surfaced as a false `NO_MATCH_WITHIN_COVERAGE` (a silent zero).
`TapError` -> the adapter's `QUERY_FAILED` with a reason (never a silent zero,
parent 3.2). A regression test
(`test_binary2_votable_raises_documented_boundary_error`) covers it. Most TAP
sync queries return TABLEDATA; Gaia/SIMBAD default to TABLEDATA for small sync
queries per IVOA TAP 1.1. The first live run should be checked for BINARY2
responses; if any appear, implement the decoder then (option A) with its own
round-trip tests.

No new dependency was added (crossmatch/uv.lock unchanged).

## 4. Frozen-doc supersessions (flagged, not edited)

`PHASE2_LIVE_CATALOG_SCOPE.md` is read-only; two of its lines are now
superseded by this tract and are recorded here instead:

- "gaia_dr4_live and simbad_live stay untouched ... refactoring them onto the
  base is a TODO cleanup" (Shared completion-session additions) - the refactor
  is now DONE (Tract 4).
- PoC boundary #1 "VOTable BINARY2 deferred ... Follow-up item" - now
  dispositioned as option B (explicit raise; the decoder stays deferred).

`services/crossmatch/TODO.md` notes 14 and 25 are updated to match.

## 5. Root README status

The root README "## Status" paragraph was materially stale (it claimed GitHub
remote creation/push require interactive device authorization). Replaced with
the accurate state: architecture validated + §4.5 revision applied, Phase 1
closed out, eight tested services across seven packages, test snapshot as of
2026-12-17, remote via Composio (fast-forward per session, 528 blobs), local
git stale, human-only list pointer, MP4 local-only note. The Storage and
Contents sections are preserved unchanged.