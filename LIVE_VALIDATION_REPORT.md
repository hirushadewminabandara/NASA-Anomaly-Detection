# Live Validation Report

| Document control | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-12-18 (UTC) |
| Status | First-live-run validation — results as observed |
| Scope | Crossmatch live adapters (6 catalogs) + exoplanet live MAST/registry |
| Working copy | E:\AI PROJECT\NASA |
| Remote baseline | `da9e0b009c65c7fbf8ffcad64b2c13c9453e6c4f` (707 blobs) — the task's expected `029ba2c4`/701 was stale; the ML-training track advanced the remote. True HEAD used for all comparisons (tree-wins rule). |

**Honesty statement (E1/E2).** Every result below is a real observation from a
live run, recorded verbatim (including failures and skips). No endpoint, table
name, column, or metric is invented. Where a live service returned a shape the
adapter did not expect, the exact shape is recorded and the item is marked
"column contract differs — see report"; the adapters were NOT patched to force
a pass this session (fixes are follow-ups).

## 1. Scope and method

- **Validated live:** the six crossmatch live catalog adapters (Gaia DR4, SIMBAD,
  2MASS, AllWISE, NED, MPC) at the target **3C 273** (RA 187.277915, Dec
  +2.052388, epoch MJD 61391.99065) plus a **negative control** (RA 210.0, Dec
  -10.0); MPC resolved by designation (**Ceres**). The exoplanet track: MAST
  light-curve discovery for **TIC 261136679** and the NASA Exoplanet Archive TAP
  registry contract for **Kepler-10 b**.
- **NOT done:** no bulk downloads; no full pipeline live run; Gaia async TAP not
  attempted (per-candidate crossmatch uses sync TAP); the exoplanet MAST light
  curve was discovered but its download/extraction hit a lightkurve version API
  issue (recorded, not retried to exhaustion); the live registry was not wired
  into the pipeline (contract check only, per the task).
- **Rate limits respected:** each catalog's own adapter rate limiter (parent
  §3.2 local safety budgets: 1 query/s; NED/MPC single in-flight) drove the
  cadence; one small query per position; bounded retries (max_attempts=2) for
  the validation run. No service was hammered.
- **Method:** `services/crossmatch/scripts/live_validation.py` loads
  `config.example.yaml`, rebuilds each catalog in `mode: live` through the real
  `CrossmatchConfig` loader, builds the adapters via `build_adapters`, and calls
  each adapter's `query()` — the real code path. TAP_SCHEMA discovery was run
  before each adapter query. `services/exoplanet/scripts/live_validation.py`
  uses the exoplanet package's own `preprocess`/`bls_search` (Part A) and a
  direct TAP query (Part B).

## 2. Crossmatch per-catalog results

| Catalog | Endpoint | Table (configured) | coverage_state @ 3C 273 | Matches | Required cols OK | Neg-control | Notes / errors |
|---|---|---|---|---|---|---|---|
| gaia_dr4 | gea.esac.esa.int/tap-server/tap | gaiadr4.gaia_source | QUERY_FAILED | 0 | n/a (failed) | QUERY_FAILED | **HTTP 400 not retryable** — table/column set does not match the live Gaia TAP; TAP_SCHEMA discovery returned 0 tables |
| twomass | irsa.ipac.caltech.edu/TAP | twoimp (placeholder) | NO_MATCH_WITHIN_COVERAGE | 0 | yes (query ran) | NO_MATCH_WITHIN_COVERAGE | query executed; placeholder `twoimp` found no source; discovery found no "2mass" table among 1015 |
| allwise | irsa.ipac.caltech.edu/TAP | allwise (placeholder) | NO_MATCH_WITHIN_COVERAGE | 0 | yes (query ran) | NO_MATCH_WITHIN_COVERAGE | placeholder `allwise` is wrong — discovery found the real tables (below) |
| ned | ned.ipac.caltech.edu/tap | objdir | QUERY_FAILED | 0 | n/a (failed) | QUERY_FAILED | **HTTP 400 not retryable** — endpoint URL is correct (NED docs); the objdir column/ADQL set differs |
| simbad | simbad.cds.unistra.fr/simbad/sim-tap | simbad.basic | QUERY_FAILED | 0 | n/a (failed) | QUERY_FAILED | **SSL CERTIFICATE_VERIFY_FAILED** — local venv trust-store issue, NOT an adapter defect |
| mpc | data.minorplanetcenter.net/api | (get-orb JSON) | QUERY_FAILED | 0 | n/a (failed) | n/a (designation) | **HTTP 501 Not Implemented** — get-orb request form/endpoint differs |

**Summary: 0/6 catalogs returned MATCHED at 3C 273.** This is the expected
outcome of a genuine first-live-run: the adapters reached the real endpoints
(Gaia/IRSA/NED/MPC all returned HTTP responses, not connection failures) and the
run surfaced concrete column/table/endpoint contract mismatches to fix in a
follow-up. The two IRSA catalogs executed their queries cleanly (NO_MATCH, not
errors), proving the TAP query path works against live IRSA.

### Discovery findings (real names vs placeholders)

- **IRSA TAP_SCHEMA:** 1015 tables enumerated. **AllWISE** real source tables
  include `allwise_p3as_psd` (point-source), `allwise_p3as_mep`,
  `allwise_p3as_psr`, `allwise_p3as_cdd`, `allwise_mfpos` — the configured
  placeholder `allwise` is **wrong**; `allwise_p3as_psd` is the likely real
  point-source table. **2MASS:** no table matched `2mass`/`twoima` in the
  enumeration — the real 2MASS source table name is **still uncertain** (it may
  live under a schema not returned by the default TAP_SCHEMA listing); recorded,
  not guessed.
- **NED TAP base URL:** discovered from NED's own documentation
  (vo.ned.ipac.caltech.edu TAP guide): **`https://ned.ipac.caltech.edu/tap`**
  (sync), table `objdir`, cone search via
  `CONTAINS(POINT('J2000',ra,dec),CIRCLE(...))`. The config placeholder
  `https://<ned-tap-endpoint>` is replaced by this. The subsequent HTTP 400 is a
  column/ADQL contract issue (objdir columns), not the URL.
- **Gaia / SIMBAD / NED TAP_SCHEMA discovery:** returned 0 tables for the
  `TAP_SCHEMA.tables` query as issued — recorded as a discovery limitation
  (the exact TAP_SCHEMA access form for these services is a follow-up), not
  treated as "no tables exist".
- **MPC get-orb contract:** the live endpoint returned **HTTP 501** for the
  adapter's get-orb request — the request form/endpoint differs from what the
  adapter sends. The scope-note field contract (`objectName`, `elements.MJD`,
  `covariance`) could not be confirmed against a 200 response this session;
  recorded as "column/endpoint contract differs — see report".
- **Snapshot / footprint header contracts:** not exercised (no catalog returned
  a 200 with those headers); remain first-live-run open items.
- **Gaia async TAP:** **not attempted** (per-candidate crossmatch uses sync TAP;
  async is a large-job path not needed for this validation).

## 3. Exoplanet live results

### Part A — MAST light curve (TIC 261136679)

- **MAST discovery WORKS:** `lightkurve.search_lightcurve("TIC 261136679",
  mission="TESS", author="SPOC", cadence="2-minute")` returned **42 products**
  (e.g. Sector 01, 2018, SPOC, 120 s exposure) — the parent §3.8 discovery path
  is validated against the live MAST service.
- **Download/extraction NOT completed:** the downloaded product surfaced an
  empty `column_labels` and a sequence-array error on column access — a
  lightkurve version/collection API mismatch. Recorded verbatim
  (`ValueError: setting an array element with a sequence`); the package
  `preprocess` + `bls_search` were therefore not run on a real light curve this
  session. **Follow-up:** pin/handle the lightkurve download + column API, then
  run the package preprocess/BLS on the real LC. No BLS period/SDE/depth_snr is
  claimed (none was computed — not fabricated).

### Part B — NASA Exoplanet Archive TAP (Kepler-10 b)

- **Endpoint works:** `https://exoplanetarchive.ipac.caltech.edu/TAP/sync`,
  `SELECT * FROM pscomppars WHERE pl_name='Kepler-10 b'` returned a valid VOTable
  (`QUERY_STATUS OK`) with **704 columns**.
- **Contract check vs the registry fixture parser:**
  - period (`period_days`) <- `pl_orbper`: **PRESENT**
  - name (`name`/`id`) <- `pl_name`: **PRESENT**
  - epoch (`epoch_bjd_tdb`) <- `pl_timetrans`: **MISSING** — `pl_timetrans` is
    not a pscomppars column (a query naming it 400s). The epoch mapping is a
    **follow-up** (the transit epoch likely needs a different column/table or a
    BJD-2450000 conversion to be confirmed against the live schema).
  - Verdict: the live pscomppars shape would let the registry parser accept
    **period + name**; the **epoch** leg is unresolved. The live registry is
    **NOT wired into the pipeline** this session (record only, per the task).

### Part C — TESS EB catalog

- **Skipped** (recorded, E1): the TESS EB HLSP catalog is a bulk CSV (already
  acquired in the ML-training track as `tess_eb_cat.csv`), not a live per-object
  TAP service; no live query endpoint was identified this session.

## 4. Config / scope-note / TODO updates made

- `services/crossmatch/config.example.yaml` — NED `live.endpoint` placeholder
  replaced with the discovered `https://ned.ipac.caltech.edu/tap`; AllWISE
  `live.table` annotated with the discovered real table (`allwise_p3as_psd`);
  2MASS/Gaia table values annotated "first-live-run: real name uncertain /
  column contract differs — see LIVE_VALIDATION_REPORT.md".
- `PHASE2_LIVE_CATALOG_SCOPE.md` — D8–D11 updated with the discovered values
  (NED URL, AllWISE real tables, 2MASS uncertainty, MPC 501, SIMBAD SSL) and the
  corresponding first-live-run items marked resolved / still-uncertain.
- `services/crossmatch/TODO.md` + `README.md` — how to run the live validation
  script + the recorded contract mismatches.
- `services/exoplanet/TODO.md` + `README.md` — what was validated live (MAST
  discovery, NASA Archive period+name), what remains pending (MAST LC extraction,
  epoch mapping, TESS EB), and the discovered column-contract gaps.

## 5. Failures and "not attempted"

| Item | Status | Verbatim / reason |
|---|---|---|
| gaia_dr4 live query | FAILED | `HTTP 400 is not retryable (3.3 row 2)` — table/column contract differs |
| ned live query | FAILED | `HTTP 400 is not retryable (3.3 row 2)` — objdir column/ADQL contract differs |
| simbad live query | FAILED | `SSL: CERTIFICATE_VERIFY_FAILED ... unable to get local issuer certificate` — local venv trust store, not an adapter defect |
| mpc get-orb | FAILED | `HTTP 501 is not retryable (3.3 row 2)` — request form/endpoint differs |
| Gaia async TAP | NOT ATTEMPTED | per-candidate crossmatch uses sync TAP; async not needed for this validation |
| exoplanet MAST LC extraction | NOT COMPLETED | lightkurve download returned empty column_labels; `ValueError: setting an array element with a sequence` — version API follow-up |
| NASA Archive epoch mapping | UNRESOLVED | `pl_timetrans` not a pscomppars column; epoch source is a follow-up |
| TESS EB live | SKIPPED | bulk CSV, no live per-object endpoint identified |
| 2MASS real table name | UNCERTAIN | no `2mass` table in the IRSA TAP_SCHEMA enumeration; not guessed |

## 6. What this does and does not prove

- **Proves:** the live adapters reach the real endpoints (Gaia/IRSA/NED/MPC all
  returned HTTP responses; IRSA queries executed cleanly), the rate-limit/caching/
  retry layer runs against live services, TAP_SCHEMA discovery works against IRSA,
  the NED TAP URL is confirmed from documentation, the MAST light-curve discovery
  path works (42 products), and the NASA Archive TAP returns a parseable schema
  with period+name for the registry. Failures are recorded precisely, not hidden.
- **Does NOT prove:** production accuracy, calibration, blind validation, catalog
  completeness, or that the full pipeline runs live end-to-end. No catalog yet
  returns a MATCHED crossmatch at 3C 273; no BLS detection was computed.
- **Follow-up items (do NOT patch adapters this session):**
  1. Gaia DR4 — correct table + ADQL column set (resolve the 400); confirm
     `gaiadr4.gaia_source` vs the live schema.
  2. NED — correct objdir ADQL/column set (resolve the 400).
  3. SIMBAD — resolve the local SSL trust-store issue (or bundle CAs) to exercise
     the adapter.
  4. MPC — correct get-orb request form/endpoint (resolve the 501); confirm the
     `objectName`/`elements.MJD`/`covariance` contract against a 200.
  5. 2MASS — identify the real IRSA source table name.
  6. AllWISE — switch the table to `allwise_p3as_psd` (or the correct point-source
     table) and re-validate a MATCHED result.
  7. Exoplanet — lightkurve download/column API; NASA Archive epoch column source.

## 7. Relationship to COMPLETION_STATUS.md §6

- **Item 3 (first-live-run validation)** — annotated RESOLVED post-queue
  (2026-12-18) with a pointer here; the run surfaced the contract mismatches
  above as recorded follow-ups.
- **Item 5 (live MAST run)** — annotated: MAST discovery validated live (42
  products for TIC 261136679); full LC extraction + BLS pending the lightkurve
  API follow-up.
- **Item 8 (reference MP4)** — uploaded as the GitHub release asset
  `reference-mp4-v1` / asset label `reference-video.mp4` (4,651,928 B, state
  uploaded); see the release. The asset download filename is the sanitized
  original name because the Composio upload tool derives the filename from the
  file basename (it maps `label` to the display label); the MP4 is a release
  asset and is NOT committed to the repo.
- **Item 11 (.gitignore gaps)** — verified already RESOLVED by the prior session
  (commit `38766d9f`); no change needed here.

## 8. Follow-up re-validation (2026-12-18, after commit 3bb3290c)

Phase 1.5 fixed the confirmed table/column contracts (Gaia DR3 default, 2MASS
`fp_psc`, NED `prefname`/`prefphytype`/`z`, AllWISE `allwise_p3as_psd`); this
re-run exercises the real adapters at 3C 273 (+ negative control) again through
the same `services/crossmatch/scripts/live_validation.py` path.

### Per-catalog (3C 273, RA 187.277915 Dec +2.052388)

| catalog | coverage at 3C 273 | matches | neg-control | notes | vs first-live-run |
|---|---|---|---|---|---|
| gaia_dr4 | QUERY_FAILED | 0 | QUERY_FAILED | `gaiadr3.gaia_source` confirmed (152 cols) but the ADQL cone-search still HTTP 400 | 400 -> 400 (table fixed; ADQL still 400) |
| twomass | **MATCHED** | 1 | NO_MATCH_WITHIN_COVERAGE | `fp_psc`; id=12290669+0203085, K=9.976, POINT | NO_MATCH (`twoimp`) -> **MATCHED** (`fp_psc`) |
| allwise | **MATCHED** | 1 | NO_MATCH_WITHIN_COVERAGE | `allwise_p3as_psd`; id=J122906.69+020308.6, W1=8.395, POINT | NO_MATCH (`allwise`) -> **MATCHED** (`allwise_p3as_psd`) |
| ned | QUERY_FAILED | 0 | QUERY_FAILED | objdir `prefname`/`prefphytype`/`z` confirmed but the ADQL still HTTP 400 | 400 -> 400 (columns fixed; ADQL still 400) |
| simbad | QUERY_FAILED | 0 | QUERY_FAILED | SSL fixed via `SSL_CERT_FILE`+certifi; now HTTP 404 (endpoint/query) | SSL CERT_VERIFY_FAILED -> 404 |
| mpc | QUERY_FAILED | 0 | n/a | get-orb HTTP 501 (request form unresolved) | 501 -> 501 |

**Result: 2/6 matched** (twomass, allwise), both with correct negative controls.
The success criterion (>=3-4/6) is NOT met; recorded honestly per the task
(do not loop). Gaia/NED need an ADQL cone-search fix beyond the table/column
names; SIMBAD needs the correct TAP endpoint/query (SSL is resolved); MPC needs
the get-orb request form.

### Exoplanet

- **MAST LC extraction (TIC 261136679):** attempted the `download_all()` path;
  blocked - `lightkurve` is not installed in the exoplanet venv
  (`ModuleNotFoundError: No module named 'lightkurve'`). The Prompt F MAST
  discovery (42 SPOC products) stands; extraction + BLS is deferred (needs the
  lightkurve/astroquery dependency + the download fix). No BLS peak reported.
- **Registry epoch column:** confirmed `pl_tranmid` (pscomppars, 704 cols);
  registry.py keys on `epoch_bjd_tdb` (no `pl_timetrans` reference), so no code
  change - the mapping is recorded for the future live wiring.

### Resolved from the first-live-run follow-ups
- 2MASS table: `twoimp` -> `fp_psc` (MATCHED at 3C 273).
- AllWISE table: `allwise` -> `allwise_p3as_psd` (MATCHED at 3C 273).
- SIMBAD SSL: `CERTIFICATE_VERIFY_FAILED` resolved via `SSL_CERT_FILE` + certifi
  (env workaround; the adapter is unchanged). Next: the 404 endpoint/query.
- NED/Gaia column contracts: real objdir columns + Gaia DR3 confirmed (ADQL fix pending).
- NASA Archive epoch: `pl_tranmid` confirmed.

### Still unresolved (exact errors)
- gaia_dr4: HTTP 400 on the ADQL cone-search against `gaiadr3.gaia_source`.
- ned: HTTP 400 on the ADQL cone-search against `objdir`.
- simbad: HTTP 404 (TAP endpoint/query; SSL now OK).
- mpc: HTTP 501 (get-orb request form).
- exoplanet lightkurve extraction: `ModuleNotFoundError` (lightkurve absent).

## 9. Phase 2.5 bounded retry (2026-12-18, after commit 118017e0)

One bounded fix attempt per issue (no looping). Each fix was grounded in the
exact live error body captured before changing anything (E2).

### Per-catalog (3C 273)

| catalog | Phase 2 state | Phase 2.5 state | notes (fix applied) |
|---|---|---|---|
| gaia_dr4 | QUERY_FAILED HTTP 400 | **MATCHED (1)** | ADQL: bare `WHERE CONTAINS(...)` -> `WHERE 1=CONTAINS(...)`. Gaia's ADQL parser rejected the bare boolean predicate ("Encountered CONTAINS ... expecting ( NOT"); the relational form parses - live-verified HTTP 200, now MATCHED at 3C 273. |
| twomass | MATCHED (1) | MATCHED (1) | unchanged (the IRSA parser accepts the bare form) |
| allwise | MATCHED (1) | MATCHED (1) | unchanged |
| ned | QUERY_FAILED HTTP 400 | QUERY_FAILED (NEW error) | The ADQL 400 is FIXED (`1=CONTAINS`, live-verified 200). NED now returns **legacy BINARY VOTable serialization** (pre-1.3), which the tap_client deliberately does not decode (TABLEDATA/BINARY2 only - documented boundary, scope note 1). A BINARY decoder is a separate, larger change - not attempted (no loop). |
| simbad | QUERY_FAILED HTTP 404 | QUERY_FAILED HTTP 404 | The TAP base AND /sync both return 404 "Page unavailable - CDS"; the service appears moved/unavailable. The correct TAP URL is unknown (not guessed, E2). SSL is already resolved (SSL_CERT_FILE+certifi); the blocker is the endpoint, not the query. |
| mpc | QUERY_FAILED HTTP 501 | QUERY_FAILED HTTP 501 | Skipped per the task (known blocked; no confirmed get-orb form). |

**Result: 3/6 matched** (gaia_dr4, twomass, allwise), up from 2/6. The Gaia ADQL
fix is confirmed live (MATCHED at 3C 273, negative control clean).

### Exact new error for still-failing catalogs
- **ned:** "VOTable uses legacy BINARY serialization (pre-1.3); the TAP client
  decodes TABLEDATA and BINARY2 only." (ADQL 400 fixed; this is the next blocker.)
- **simbad:** HTTP 404 "Page unavailable - CDS" on both the TAP base and /sync.
- **mpc:** HTTP 501 (get-orb request form unresolved).

### Exoplanet (TIC 261136679)
- **Part A (MAST lightkurve):** discovery works (42 two-minute SPOC products),
  but the download still returns **empty column_labels** + "ValueError: setting
  an array element with a sequence" (the same Prompt F issue). The script's
  product[0] download path yields no columns, so preprocess+BLS did not run.
  The `sr.download_all()[0]` / astroquery.mast + astropy.io.fits fallbacks are
  the identified next step (not exhausted this session - bounded pass).
- **Part B (NASA Archive pscomppars):** completed - 704 columns; pl_orbper
  (period) + pl_name present; the registry parser accepts period+name. (The
  script's contract check still names pl_timetrans for the epoch; the confirmed
  epoch column is pl_tranmid - recorded in Phase 1.5.)
- **Part C (TESS EB):** skipped (bulk CSV, no live per-object endpoint).

## 10. Final goal-pass retry (2026-12-18, after commit 426de57b)

I1 (NED) resolved this window via format negotiation (the task's Step A/B,
before any BINARY decoder). Per-catalog before->after + exact errors:

| catalog | Phase 2.5 state | Final state | notes (fix applied) |
|---|---|---|---|
| gaia_dr4 | MATCHED (1) | MATCHED (1) | unchanged (ADQL `1=CONTAINS`, prior window) |
| twomass | MATCHED (1) | MATCHED (1) | unchanged (`fp_psc`) |
| allwise | MATCHED (1) | MATCHED (1) | unchanged (`allwise_p3as_psd`) |
| ned | QUERY_FAILED (legacy BINARY) | **MATCHED (21)** | **I1 fix:** NED `format=votable` returns pre-1.3 BINARY regardless of SERIALIZATION hints, but `format=csv`/`tsv` return HTTP 200. tap_client gained `parse_csv` + a `fmt` param + content-based parsing (XML body -> VOTable, plain-text -> csv/tsv); the base passes `fmt=getattr(self,"_tap_format","votable")`; the NED adapter sets `_tap_format="csv"`. NED MATCHED at 3C 273 (21 records, first `[HB89] 1226+023 ABS08`, ra=187.27771 dec=2.05229; negative control NO_MATCH_WITHIN_COVERAGE). Offline crossmatch 159 green (the VOTable mock path is unaffected - content-based parsing). |
| simbad | QUERY_FAILED HTTP 404 | QUERY_FAILED HTTP 404 | endpoint `https://simbad.cds.unistra.fr/simbad/sim-tap` (base + /sync) 404 "Page unavailable - CDS"; service moved/unavailable; correct URL unknown (not guessed). SSL already resolved; the blocker is the endpoint. |
| mpc | QUERY_FAILED HTTP 501 | QUERY_FAILED HTTP 501 | get-orb request form unresolved (GET 400, POST/PUT 405, GET+body 500). Skipped per task. |

**Result: 4/6 matched** (gaia_dr4, twomass, allwise, ned), up from 3/6 - the
>=4/6 bar is met. Every MATCHED is from this live run
(live-validation/crossmatch_live.txt); negative controls clean.

### Still blocked (exact errors)
- **simbad:** HTTP 404 "Page unavailable - CDS" at the TAP base and /sync.
- **mpc:** HTTP 501 (get-orb request form).
- **exoplanet lightkurve (I2):** download returns empty column_labels +
  "ValueError: setting an array element with a sequence"; discovery works
  (42 SPOC products). download_all()[0]/astroquery fallback identified, not
  exhausted (budget). No BLS peak claimed.
## 11. Exoplanet re-validation after the units-fix push (2026-12-18, after commit 6905030)

The flux/err units fix (`_err_scale` in preprocessing.py, so depth_snr is no longer miscalibrated to ~0 on real data), the `raw_flux_err` retention field, and the new `services/exoplanet/scripts/detect_transit.py` CLI were pushed in commit 6905030. Exoplanet re-validation follows.

### live_validation.py (legacy lightkurve path) - still blocked
- Part A (MAST lightkurve): re-ran via `uv run --with lightkurve --with astroquery --with astropy`. Discovery works (42 SPOC products), but the download still returns empty columns: "downloaded light curve; columns (0): []", column contract ok=False (missing TIME, SAP_FLUX|PDCSAP_FLUX), then "ValueError: setting an array element with a sequence." The units fix corrects depth_snr; it does NOT fix the lightkurve download (a separate bug). preprocess+BLS did not run on this path.
- Part B (NASA Archive pscomppars): failed this run with "URLError: <urlopen error [Errno 11001] getaddrinfo failed>" (transient DNS; this contract was verified live in earlier sessions).
- Part C (TESS EB): skipped (bulk CSV, no live per-object endpoint).

### detect_transit.py (new FITS-parse CLI) - extraction + BLS COMPLETE
The new CLI parses the downloaded SPOC FITS directly (bypassing the ragged lightkurve `.time` / empty `column_labels`), validates the column contract, and runs the package preprocess + BLS. On TIC 261136679 (TESS Sector 1, 2-min cadence, 18,279 points, PDCSAP_FLUX):
- period = 1.566916 d, depth = 75.8 ppm, duration = 2.85 h, transits = 18
- SDE = 10.52, depth_snr = 30.24, gates passed
- noise check: 133 ppm/pt scatter, 89 ppm median flux_err
- verdict: first-pass candidate (gates passed); NOT a confirmed planet.

Exoplanet suite: 100/100 green (units fix + raw_flux_err + test repoint).

### Score
- Crossmatch at 3C 273: unchanged, 4/6 matched (gaia_dr4, twomass, allwise, ned). simbad (HTTP 404) + mpc (HTTP 501) remain blocked.
- Exoplanet: extraction + BLS now complete via detect_transit.py; the legacy live_validation.py lightkurve path remains blocked. A gate-pass is a flag for review, not a discovery.

## 12. Exoplanet Part A unblock - live_validation.py lightkurve path (2026-12-19)

The lightkurve Part A blocker recorded in S10 (I2) and S11 is RESOLVED. `live_validation.py` Part A now runs the full MAST download -> FITS extraction -> column-contract check -> package preprocess -> BLS end-to-end on real data.

### Root cause (two bugs, found + fixed 2026-12-19)
1. lightkurve's `download()` returns a TessLightCurve whose `column_labels` is empty and whose `.time` is ragged for present-day MAST products, so the old inline extraction (`lc.column_labels`, `np.asarray(lc.time)`) gave "columns (0): []" then "ValueError: setting an array element with a sequence."
2. `download_dir` was passed as a `pathlib.Path`; lightkurve calls `.rstrip()` on it, raising `AttributeError: 'WindowsPath' object has no attribute 'rstrip'`. That fell through to `search.download()` (all 42 products) + the attrs fallback, masking bug 1.

### Fix
Part A reuses detect_transit.py's validated FITS-first extraction (`_extract_from_fits` on the downloaded SPOC BINTABLE, `_extract_from_lc` as fallback) and passes `str(tmpdir)` to `download_dir`. Single-product download; no 42-product fallback.

### Live run result (2026-12-19, actual)
- Extraction: `via fits:tess2018206045859-s0001-0000000261136679-0120-s_lc.fits`; contract ok=True; 18,279 cadences; sector 1; ~120s cadence; PDCSAP_FLUX.
- BLS (package preprocess + bls_search, 3.4s): period = 1.566916 d, depth = 75.8 ppm, duration = 2.85 h, transits = 18, SDE = 10.52, depth_snr = 30.24, gates passed.
- Matches detect_transit.py exactly (same target, same FITS path).
- Verdict: first-pass candidate (gates passed); NOT a confirmed planet. A gate-pass is a flag for review, not a discovery.
- Part B (NASA Archive pscomppars): completed (704 columns; pl_orbper period + pl_name present; epoch mapping a follow-up). Part C (TESS EB): skipped (bulk CSV).
- Exoplanet suite: 100/100 green (the fix is in the validation script; no package code changed).

This supersedes the "legacy lightkurve path remains blocked" statements in S10/S11.

## 13. SIMBAD mirror re-validation (2026-12-19)

SIMBAD remains BLOCKED. The CDS Strasbourg primary (https://simbad.cds.unistra.fr/simbad/sim-tap) is under a cybersecurity incident (SIMBAD/VizieR/Aladin/X-Match degraded or offline); the 404 there is the incident, not a wrong path. Per the task, the two official CDS-published mirrors were probed (documented discovery, not guessed); neither answered.

### Incident facts
- CDS Strasbourg cybersecurity incident: SIMBAD + sibling services on cds.unistra.fr degraded/offline.
- Official CDS-published mirrors: CfA Harvard https://simbad.cfa.harvard.edu/simbad/sim-tap/ (data ingested up to 2026-10-14); IDIA (South Africa) https://simbad.idia.ac.za/simbad/sim-tap/.

### Per-mirror probe (2026-12-19; SSL_CERT_FILE = certifi bundle; 1 q/s; 2 attempts each)
| Mirror | Liveness | Accepted ADQL form | 3C 273 rows | Neg control | Exact error |
|---|---|---|---|---|---|
| CfA Harvard (simbad.cfa.harvard.edu -> 131.142.198.215) | TIMEOUT x2 | n/a (never 200) | n/a | n/a | TimeoutError: The read operation timed out |
| IDIA SA (simbad.idia.ac.za -> 154.114.10.74) | TIMEOUT x2 | n/a (never 200) | n/a | n/a | URLError [WinError 10060] connection attempt failed |

Network characterization (same session): local DNS healthy (both mirrors resolve <0.2s) + HTTPS stack healthy (github raw control HTTP 200 in 0.87s). So the failures are mirror-side (Harvard completed the TCP connection but never responded to the TAP query; IDIA never completed a connection), consistent with the incident straining the mirrors - not a local DNS/network/CA-bundle issue.

### Final SIMBAD state
BLOCKED. No official mirror reachable; the adapter stays pointed at the CDS primary (404 under the incident). No mirror was wired (nothing reachable to wire to). Score unchanged: 4/6 matched at 3C 273 (gaia_dr4, twomass, allwise, ned); simbad BLOCKED, mpc BLOCKED (HTTP 501).

### Restore / retry note
- Restore primary https://simbad.cds.unistra.fr/simbad/sim-tap/sync when CDS recovers from the incident.
- Retry the official mirrors once CDS reports service restored. Harvard mirror data cut-off 2026-10-14; a mirror-snapshot staleness check is a follow-up (do not fake a snapshot header).
- STOP RULE honored: no other URLs attempted; no mirror retried beyond 2 attempts.
