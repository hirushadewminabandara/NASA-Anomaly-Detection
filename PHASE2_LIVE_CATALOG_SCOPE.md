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

Proof of concept covers **Gaia DR4 + SIMBAD only**. The other 4 catalogs
(2MASS, AllWISE, NED, MPC) follow the identical pattern in follow-up
sessions — recorded in `services/crossmatch/TODO.md`. They share the same
TAP/ADQL + cone-search shape; 2MASS/AllWISE/NED add IRSA/NED-specific
endpoints and (NED) the published 1 query/s + single-automated-query limit.

---

## PoC boundaries & validation items (recorded, not guessed)

1. **VOTable BINARY2 deferred** — TABLEDATA parsing only (stdlib); BINARY2
   (binary streams) needs a binary parser; most TAP sync queries return
   TABLEDATA or CSV. Follow-up item.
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