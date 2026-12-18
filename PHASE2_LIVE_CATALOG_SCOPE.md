# Phase 2 Option B — Live Catalog Integration: Scope & Design Decisions

**Status:** implemented (proof of concept)
**Date:** 2026-12-16
**Scope:** `services/crossmatch/` live-mode additions (crossmatch freeze lifted
ONLY for this work, per the task's F3). All other siblings are read-only.
**Related:** `ASTRA_Implementation_Architecture.md` §3.2 (source adapter
matrix), §3.3 (failure/retry rules), §3.7 (CatalogAdapter protocol);
`PHASE1_EXIT_REVIEW.md` §6 (Option B = live catalog integration).

---

## D1 — Where live mode lives

Inside the **crossmatch package**, as a new subpackage
`src/crossmatch/live/`:

| Module | Role |
|---|---|
| `rate_limiter.py` | token-bucket limiter, one instance per catalog (parent §3.2 local safety budgets) |
| `cache.py` | in-memory TTL cache keyed by (catalog, release, canonical query, region) |
| `http_client.py` | §3.3 retry policy (full jitter, Retry-After, max 8 attempts) + circuit breaker |
| `tap_client.py` | TAP sync/async query + VOTable parsing (stdlib `xml.etree`) |
| `gaia_dr4_live.py` | Gaia DR4 live adapter (CatalogAdapter protocol) |
| `simbad_live.py` | SIMBAD live adapter (CatalogAdapter protocol) |

The fixture-backed adapters (`src/crossmatch/adapters/*.py`) stay **UNCHANGED**
— they are the offline/test path. The engine is mode-transparent: `build_adapters`
selects the fixture or live adapter per catalog from `CatalogConfig.mode`;
the per-catalog loop and all scoring are untouched.

**HTTP library decision (documented, per D5):** stdlib-only —
`urllib.request` for transport, `xml.etree.ElementTree` for VOTable
TABLEDATA parsing, `http.server` for the offline test mock. **No new
dependencies** (crossmatch keeps PyYAML-only); `pyproject.toml` is unchanged.
Rationale: the PoC's value is the architecture (rate limiting, caching,
retry, circuit breaking, failure states), not the HTTP library; zero new
deps keeps the dependency surface minimal per the module's stated posture
(adapter_protocol.py: "keeps the dependency surface at PyYAML only").

## D2 — Catalog endpoints and rate limits (verified against parent §3.2)

| Catalog | TAP endpoint (parent §3.2) | Local safety budget |
|---|---|---|
| Gaia DR3/DR4 | `https://gea.esac.esa.int/tap-server/tap` (sync/async TAP/ADQL) | 1 query/s, 1 large async job |
| SIMBAD | `https://simbad.cds.unistra.fr/simbad/sim-tap` | 1 query/s, single concurrency |

These are **defaults in the code's config parsing** (and the commented
examples in `config.example.yaml`); deployments may configure stricter
limits. `Retry-After` is honored even beyond the 300 s backoff cap (§3.3).
Endpoints are configuration, never hardcoded in adapters.

## D3 — Cache strategy

In-memory TTL cache (default 3600 s for per-candidate queries; configurable
via `live.cache_ttl_s`). Key = canonical (catalog, release, ADQL string,
region) with floats rounded to 1e-6 and dict keys sorted — so equivalent
queries (param order, sub-masdeg jitter) hit the same entry, satisfying
§3.2's "cache by release+ADQL+region". Release-manifest verification
(§3.2's 24 h snapshot cadence) is **deferred**: the PoC caches query
results, not release metadata; disk persistence is deferred (TODO.md).

## D4 — Config

Per-catalog `mode: fixture | live` in `config.example.yaml` (commented
examples for gaia_dr4 + simbad; **default `fixture`** — the 60 existing
crossmatch tests use fixture mode and stay green). `CatalogConfig` gains
`mode` (default `"fixture"`) and `live: LiveSettings | None`; config
schema_version stays `astra.crossmatch.config.v1` (additive optional keys,
same convention as the integration harness). `mode: live` requires a
`live` block with `endpoint` (validated at load, every problem listed).

## D5 — Test approach (offline)

Local mock HTTP server (`http.server` on an ephemeral port, per-test
scripted response plans) serving VOTable fixtures from
`tests/fixtures/live/` (XML text — no binaries). Tests exercise the **real**
HTTP client / TAP client / adapter code paths against the mock; the low-level
retry/jitter/breaker unit tests inject a scripted transport (no sockets at
all). **No real network at test time** (AC6, every prior phase's rule).
Injected clocks (`monotonic` + wall-clock ISO) keep rate-limiter, cache,
breaker, and `retrieved_at` fully deterministic in tests.

## D6 — Failure states (per §3.3; verified against tiers.py/adapter_protocol.py)

| Condition | Behavior |
|---|---|
| timeout / connection error | retry (§3.3 list includes network reset); exhausted → `QUERY_FAILED` |
| 408/425/429/500/502/503/504 | full-jitter retry `min(300, 2^(attempt-1))`, ≤ 8 attempts, Retry-After honored beyond cap; exhausted → `QUERY_FAILED` |
| 400/404/413/422 | no retry → `QUERY_FAILED` with reason (quarantine-descriptor emission is a live-ops follow-up, TODO.md) |
| 401/403 | no retry; critical health event recorded (adapter `critical_events` + hook); `QUERY_FAILED`; checkpoint retained (nothing to rotate automatically) |
| circuit open (5 failures/60 s) | fast-fail `CircuitOpenError` → `QUERY_FAILED`; half-open probe after 60 s |
| schema drift (unexpected/missing response shape) | `QUERY_FAILED` with reason (never coerced silently) |
| empty result within coverage | `NO_MATCH_WITHIN_COVERAGE` (existing semantics; §3.2: "Failed query is QUERY_FAILED, not no-match") |
| catalog reports outside footprint | `OUTSIDE_FOOTPRINT` (state exists; live detection deferred — needs per-catalog footprint metadata, TODO.md) |
| stale snapshot (response carries an older snapshot than policy age) | `STALE_SNAPSHOT` (SIMBAD: `snapshot_max_age_h`, default 6 h per §3.2; activates when a response/mirror exposes a snapshot date) |

## D7 — Scope boundary

The Option B proof of concept now covers **all 6 required catalogs**:
Gaia DR4 + SIMBAD (first PoC session) and 2MASS + AllWISE + NED + MPC
(completion session, decisions D8–D11 below). The first PoC covered only
Gaia DR4 + SIMBAD; the remaining 4 followed the identical pattern on the
same live layer.

## D8 — 2MASS live (completion session)

- **Protocol:** IRSA TAP (cone search on the 2MASS PSC/XSC source table);
  endpoint configurable (`live.endpoint`, example default
  `https://irsa.ipac.caltech.edu/TAP`); table configurable
  (`live.table`, example `twoimp` — **first-live-run validation item**,
  same category as the Gaia/SIMBAD column names).
- **Query:** cone search selecting `designation, ra, dec, j_m, h_m, k_m`;
  required columns `designation, ra, dec` (missing → `QUERY_FAILED` schema
  drift, never coerced). Match mapping: `mag = k_m` (band `K`), J/H in
  `extra`; morphology POINT (2MASS PSC point sources); covariance =
  systematic-floor scaffold default (same documented convention as Gaia).
- **Rate limit:** 1 query/s (parent §3.2 local safety budget); concurrency
  default 1.
- **Cache TTL:** configurable (`live.cache_ttl_s`, default 3600 s).
- **Failure states (per §3.3/§3.7):** timeout/429-exhausted/5xx/403 →
  `QUERY_FAILED`; empty-in-coverage → `NO_MATCH_WITHIN_COVERAGE`;
  response header `X-Footprint-Status: outside` → `OUTSIDE_FOOTPRINT`;
  `X-Snapshot-Date` older than `snapshot_max_age_h` → `STALE_SNAPSHOT`
  (conditional contracts — the live IRSA service's footprint/snapshot
  metadata source is a follow-up, TODO).

## D9 — AllWISE live (completion session)

- **Protocol:** IRSA TAP (cone search on the AllWISE source table);
  endpoint/table configurable (example table `allwise` — first-live-run
  validation item).
- **Query:** cone search selecting `designation, ra, dec, w1mpro, w2mpro`;
  required `designation, ra, dec`; `mag = w1mpro` (band `W1`), W2 in
  `extra`; W1/W2 blending + color/morphology flags are a follow-up
  (parent §3.2 mentions blending; the PoC carries the mags only).
- **Rate limit:** 1 query/s; concurrency default 1; cache TTL configurable.
- **Failure states:** identical contract to D8 (same conditional
  footprint/snapshot headers).

## D10 — NED live (completion session)

- **Protocol:** NED TAP/ADQL on `objdir` (parent §3.2); anonymous public
  access; endpoint configurable (the exact NED TAP base URL is a
  **first-live-run validation item** — the parent names the protocol and
  table but not the URL; the config example carries a documented
  placeholder).
- **Query:** cone search selecting `designation, ra, dec, otype, redshift`;
  required `designation, ra, dec`; morphology/diameter/aliases map into
  `extra` when present (parent §3.2 field list); `otype` → morphology via
  the same simple galaxy/point mapping as SIMBAD (richer NED morphology
  codes are a follow-up).
- **Rate limit (parent §3.2, stricter than the others):** **at most 1
  query/s AND one automated query at a time** — enforced by the token
  bucket (rate) plus a `ConcurrencyGuard` (`live.concurrency`, default 1)
  around the in-flight query. A `concurrency > 1` setting for NED would
  violate parent §3.2 (config comment warns).
- **Aggregator rule (parent §3.7):** NED remains an aggregator — the
  engine's `aggregator_suppressed` logic is NOT bypassed (no engine
  change); verified by an engine-level test (NED contributes nothing to
  the known logit when the underlying catalog already matched).
- **Cache TTL:** configurable; snapshot staleness via the conditional
  `X-Snapshot-Date` contract (NED publishes daily snapshot/version checks
  per §3.2; the release-manifest check is a follow-up).

## D11 — MPC live (completion session)

- **Protocol:** MPC single-object API — `get-orb` JSON (parent §3.2:
  `https://data.minorplanetcenter.net/api/get-orb`; base URL
  configurable). The API is single-object and **NOT used per alert** in
  production (parent §3.2); the PoC exercises the resolution path only.
- **Query:** resolve the candidate object **by designation when
  available** (`QueryConstraints.designation` — a new additive field; the
  engine does not yet wire a designation from the candidate record, a
  documented follow-up). Position-only queries without a designation
  cannot resolve an ephemeris → `QUERY_FAILED` with reason → engine maps
  to `SCREENING_UNAVAILABLE` — **never automatic clearance** (parent
  §3.2).
- **Ephemeris checks (parent §3.2):** missing orbital covariance in the
  response → `QUERY_FAILED` (→ `SCREENING_UNAVAILABLE`); ephemeris epoch
  (`elements.MJD`) older than `snapshot_max_age_h` (MPC example config
  sets 24 h per the parent's daily refresh cadence) → `STALE_SNAPSHOT`
  (→ `SCREENING_UNAVAILABLE`). A definitive 404 (object not in MPC) →
  `NO_MATCH_WITHIN_COVERAGE` (→ `SCREENED_CLEAR`: a genuine no-match, not
  a missing-covariance case).
- **Never `SCREENED_CLEAR` without fresh ephemeris + covariance:**
  enforced — only a resolved object with present covariance and a fresh
  epoch yields `MATCHED` (hypothesis `KNOWN_SOLAR_SYSTEM_OBJECT` → engine
  `POSSIBLE_MOVING_OBJECT`); every other path lands on a state the engine
  maps to `SCREENING_UNAVAILABLE` or a genuine no-match. Verified by tests.
- **Rate limit:** 1 req/s (local safety budget); concurrency 1
  (`ConcurrencyGuard`).
- **PoC simplifications (documented):** the resolved match carries the
  candidate position (ephemeris position propagation via local
  ASSIST/REBOUND is a follow-up — parent §3.2 names it); the response
  JSON field contract (`objectName`, `elements.MJD`, `covariance`) is a
  first-live-run validation item; the aperture formula mirrors the
  fixture MPC adapter's parent §3.7 formula (dt = 0).
- **No new HTTP layer needed:** `HttpClient.request` already returns raw
  bytes; the MPC adapter parses JSON itself (no `tap_client` change).

## Shared completion-session additions

- `live/base.py` — `LiveQueryAdapterBase`: the shared per-catalog wiring
  (limiter, TTL cache, breaker, `ConcurrencyGuard`, HTTP/TAP clients,
  critical-event recording) and the shared failure/metadata helpers
  (`_failed_result`, `_footprint_status`, `_stale_snapshot`, `_as_float`,
  `_within_radius`). The 4 new adapters build on it; **gaia_dr4_live and
  simbad_live stay untouched** (pushed, 103 tests green — zero regression
  risk; refactoring them onto the base is a TODO cleanup).
- `live/rate_limiter.py` — additive `ConcurrencyGuard` (semaphore-based
  in-flight limit; NED/MPC `concurrency=1`).
- `adapter_protocol.py` — additive `QueryConstraints.designation: str = ""`
  (default keeps every existing construction valid; fixture adapters
  ignore it).
- `config.py` — additive `LiveSettings.concurrency: int = 1` (+ parsing,
  validated ≥ 1).
- Generic conditional response contracts for the 4 new catalogs:
  `X-Footprint-Status: outside` → `OUTSIDE_FOOTPRINT`; `X-Snapshot-Date`
  (ISO-8601) older than `snapshot_max_age_h` → `STALE_SNAPSHOT`. SIMBAD
  keeps its own `X-SIMBAD-Snapshot-Date` contract (pushed, tested).

---

## PoC boundaries & validation items (recorded, not guessed)

1. **VOTable BINARY2 — RESOLVED (post-queue cleanup, 2026-12-17)** — the
   stdlib BINARY2 decoder is implemented in `tap_client.py` (per-row NULL
   bitmap, big-endian numerics, length-prefixed strings; wire model
   cross-checked against `astropy.io.votable` 8.0.3; 14 committed tests).
   Legacy BINARY (pre-1.3) and array columns remain explicit boundaries
   (`TapError` -> adapter QUERY_FAILED). First-live-run item: confirm which
   serialization each catalog actually returns.
2. **Column names need first-live-run validation** — the Gaia/SIMBAD ADQL
   column sets follow the parent §3.2 table descriptions and documented
   schemas at implementation time; the exact column names must be validated
   against the live services on the first real run (the mock server defines
   the PoC contract). A missing expected column → `QUERY_FAILED` (schema
   drift), never a silent default.
3. **Async TAP form contract** — sync TAP (`POST /sync`, `request=doQuery`,
   `lang=ADQL`, `query`, `format=votable`) is the per-candidate path and is
   unambiguous. The async path (Gaia large jobs, §3.2) is implemented
   submit → poll (2–60 s backoff) → fetch; the exact async field names
   follow IVOA TAP 1.1 as implemented here and are a first-live-run
   validation item. Per-candidate crossmatch does not need async.
4. **Gaia positional covariance default** — `gaia_source` carries no
   per-source position-covariance columns in the PoC selection; the live
   adapter uses the configured `systematic_floor_arcsec` as a documented
   scaffold default (var = floor², cov = 0) until per-source uncertainties
   are parsed (parent §3.7 "include covariance" is a live-integration
   follow-up). Fixture path unchanged.
5. **SIMBAD morphology mapping** — simple `otype`/`main_type` →
   Morphology mapping (galaxy → GALAXY, star → POINT, else POINT);
   SIMBAD's richer type system is a follow-up refinement.
6. **Snapshot staleness** — activates only when a response/mirror exposes a
   snapshot date (HTTP header `X-SIMBAD-Snapshot-Date` in the PoC contract);
   the release-manifest endpoint check (§3.2's 24 h/6 h cadences) is a
   follow-up.

## What this does NOT do

- No real network in tests (AC6) — mock server only.
- No fixture-adapter changes; fixture mode byte-for-byte unchanged.
- No changes to frozen siblings (ingest, triage, anomaly, diffextract,
  integration, web) or root docs (except this scope note).
- No other 4 catalogs (D7).

---

## First-live-run validation results (2026-12-18, Prompt F)

The crossmatch live adapters were exercised against the real services at 3C 273
(+ negative control RA 210/-10) via `services/crossmatch/scripts/live_validation.py`.
Full results + verbatim failures: `LIVE_VALIDATION_REPORT.md`. D8-D11 outcomes:

- **D8 (2MASS):** IRSA TAP query path works (NO_MATCH, not an error); the
  placeholder table `twoimp` found no source and no `2mass` table appeared in the
  IRSA TAP_SCHEMA enumeration (1015 tables). Real 2MASS source table name
  **still uncertain** - recorded, not guessed.
- **D9 (AllWISE):** IRSA TAP query path works; the placeholder `allwise` is
  **wrong** - TAP_SCHEMA discovery found the real point-source table
  **`allwise_p3as_psd`** (plus `allwise_p3as_mep`/`_psr`/`_cdd`, `allwise_mfpos`).
  Config updated to the discovered table.
- **D10 (NED):** TAP base URL **confirmed from NED docs**:
  `https://ned.ipac.caltech.edu/tap` (table `objdir`). Config placeholder replaced.
  The live query still 400s - the objdir ADQL/column set differs (column contract
  differs - see LIVE_VALIDATION_REPORT.md); not patched this session.
- **D11 (MPC):** get-orb request returned **HTTP 501** - the request form/endpoint
  differs; the `objectName`/`elements.MJD`/`covariance` contract could not be
  confirmed against a 200 this session. Recorded, not patched.
- **Gaia DR4 (D2):** live query 400s - the `gaiadr4.gaia_source` table/column set
  does not match the live TAP; TAP_SCHEMA discovery returned 0 tables for the
  query as issued. Column contract differs - see report.
- **SIMBAD (D2):** live query blocked by a **local SSL trust-store** issue
  (CERTIFICATE_VERIFY_FAILED), not an adapter defect.
- **Async TAP (item 3):** not attempted (sync TAP is the per-candidate path).
- **Snapshot/footprint headers (item 6):** not exercised (no 200 response carried
  them); remain open.

## Prompt G follow-up discovery (2026-12-18) - contract fixes

Second discovery round (TAP_SCHEMA + `SELECT *` FIELD names) after the
first-live-run. Results recorded per E1/E2 (read from the services, never guessed):

- **AllWISE (D9): RESOLVED** - real table `allwise_p3as_psd` confirmed via IRSA
  TAP_SCHEMA; columns designation/ra/dec/w1mpro/w2mpro all present. Adapter
  fallback default switched to `allwise_p3as_psd`; the config example already
  carried it (Prompt F). The `allwise` placeholder is confirmed wrong.
- **NASA Archive epoch (exoplanet): RESOLVED** - the transit-midpoint column is
  `pl_tranmid` (pscomppars has 704 columns; pl_tranmid + pl_tranmiderr1/2,
  pl_trandep, pl_trandur present). The registry epoch leg maps
  epoch_bjd_tdb <- pl_tranmid (BJD reference conversion to confirm). `pl_timetrans`
  (the first guess) is NOT a pscomppars column.
- **NED (D10): PARTIAL** - objdir has 26 columns; ra/dec/z confirmed. The
  adapter's `designation`/`otype`/`redshift` selections 400 because objdir uses
  different names (z, not redshift; the designation/otype names are unconfirmed).
  The full objdir column list is needed for the ADQL fix - follow-up (not guessed).
- **Gaia (D2): BLOCKED** - `TAP_SCHEMA.tables WHERE table_name LIKE 'gaiadr%'`
  returns 0 (plus a 503 on the first probe); the live Gaia TAP does not expose
  the expected TAP_SCHEMA via this query. DR3-vs-DR4 cannot be confirmed without
  guessing (E2) - a follow-up needs a different discovery path (ivo:// registry
  or the service's own schema documentation).
- **2MASS (D8): UNCERTAIN** - the `twomass` IRSA schema exposes only image tables
  (*_images); no source catalog under a 2mass/twomass filter; a broad psc/xsc
  search returned fp_psc/fp_xsc (ambiguous, not confirmed 2MASS). The `twoimp`
  placeholder is confirmed NOT a real table. The real source table name is still
  uncertain - follow-up.
- **MPC (D11): UNRESOLVED** - get-orb probes: `GET ?objectName=Ceres` -> HTTP 400
  ("Failed to decode JSON object"), `POST` -> HTTP 405. The request form (JSON
  body vs query param, path/verb) differs from the adapter's; the real contract
  needs MPC API documentation - follow-up.
- **SIMBAD (D2): BLOCKED (environment)** - SSL CERTIFICATE_VERIFY_FAILED (the
  local trust store lacks the CA / the server chain is incomplete). Not an
  adapter logic bug. Workaround: install certifi + set SSL_CERT_FILE, or add
  certifi as a disclosed dependency. The crossmatch stdlib-only stance (D5) is
  preserved this session (doc note, not a code change).

### Phase 1.5 resolutions (2026-12-18) - focused discovery retry

Retried the 5 blocked catalogs with >=2 query forms each (task hint). Outcomes:

- **Gaia: RESOLVED** - `gaiadr3.gaia_source` confirmed live (152 columns;
  source_id/ra/dec/parallax/pmra/pmdec/ref_epoch/phot_g_mean_mag present).
  `gaiadr4.gaia_source` exists but 400'd on first-live-run, so the adapter
  defaults to **DR3** (within spec - parent 3.2 "Gaia DR3/DR4"; DR4 replaces
  it when published). Adapter fallback + config default -> DR3.
- **2MASS: RESOLVED** - the real IRSA source table is **`fp_psc`** (64 columns:
  designation/ra/dec/j_m/h_m/k_m - the adapter's exact SELECT). `twomass_psc`/
  `twomass_xsc` returned no columns; `twoimp` confirmed not real. Adapter
  fallback + config default -> `fp_psc`.
- **NED: RESOLVED** - objdir's 26 columns mapped: designation -> `prefname`,
  otype -> `prefphytype`, redshift -> `z`. Adapter ADQL + row mapping +
  _REQUIRED_COLUMNS switched; the NED test mocks (ned_match.votable +
  test_engine_live_all_catalogs.py) were updated to the real schema (disclosed).
- **MPC: STILL BLOCKED** - every get-orb form fails: POST/PUT -> HTTP 405,
  GET (no body) -> HTTP 400 ("Failed to decode JSON object"), GET with a JSON
  body -> HTTP 500. `/api/` responds `{"hello": "world"}`. The endpoint appears
  moved / the contract is undocumented; recorded verbatim, kept blocked (no
  adapter change - there is no confirmed form to target).
- **SIMBAD: BLOCKED (environment)** - SSL CERTIFICATE_VERIFY_FAILED (no CA
  bundle for simbad.cds.unistra.fr in the stdlib-only venv). Workaround
  documented in README (SSL_CERT_FILE / certifi); not added this session
  (stdlib-only stance + scope). The adapter logic is not at fault.
- **Exoplanet:** epoch column confirmed `pl_tranmid`; registry.py already keys
  on `epoch_bjd_tdb` (no `pl_timetrans` reference), so no code change - the
  mapping is recorded for the future live wiring. Lightkurve extraction fix
  deferred to the Phase 2 validation-script path (`sr.download_all()[0]`).

Crossmatch 159 / exoplanet 100 - all green after the fixes.
