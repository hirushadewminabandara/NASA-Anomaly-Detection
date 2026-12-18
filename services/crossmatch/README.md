# ASTRA Crossmatch Service (Phase 1, Step 2)

Autonomous catalog cross-match for ASTRA: given a detection candidate (position,
epoch, covariance, filters, S/N), query the required catalogs (Gaia DR4, 2MASS,
AllWISE, NED, SIMBAD, MPC), propagate catalog positions to the candidate epoch,
score mutually exclusive identification hypotheses, apply dependency groups and
aggregator suppression, assign identity tiers, and evaluate automated
unidentified-candidate eligibility. Human confirmation is always required for a
discovery claim; this service never produces one autonomously.

**Phase 1 status: scaffold.** All catalog access is fixture-backed (recorded
JSON responses under `tests/fixtures/`). No network calls, no credentials.
Provisional constants and deferred calibration items are tracked in `TODO.md`.

## Layout

```
src/crossmatch/
  __main__.py            CLI entry point (python -m crossmatch)
  engine.py              orchestration: query -> propagate -> score -> tier -> eligibility
  adapter_protocol.py    shared dataclasses (CandidatePosition, CatalogMatch, ...), Hypothesis enum
  adapters/              one fixture adapter per catalog + build_adapters()
  config.py              CrossmatchConfig (validated load from YAML)
  dependency_groups.py   IR pair grouping, aggregator suppression, known-logit combination
  epoch.py               position propagation (tangent plane + 3D space-motion fallback)
  likelihood.py          Gaussian LR core, many-way posterior, prior sensitivity
  tiers.py               identity tiers (NO_MATCH/AMBIGUOUS/PROBABLE/CONFIRMED), evidence states
tests/
  conftest.py            shared fixtures + config helpers
  test_*.py              tier, likelihood, epoch, adapter, engine/CLI tests
  fixtures/
    candidates/          candidate records (schema_version astra.candidate.v1)
    catalogs/            recorded catalog responses (<catalog>_<candidate_id>.json)
config.example.yaml      authoritative default configuration
pyproject.toml           package + pytest configuration
```

## Setup and tests

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+).

```bash
uv sync --extra dev        # install package + pytest
uv run pytest              # full suite (146 tests)
```

Without installing the package (uses `pythonpath = ["src"]` from pyproject):

```bash
uv run --no-project --with pytest --with pyyaml python -m pytest -q
```

## CLI

```bash
uv run crossmatch --config config.example.yaml \
    --candidate tests/fixtures/candidates/<candidate_id>.json \
    [--output result.json]
```

Exit codes: 0 success, 2 error (bad input/config, missing fixture). The output
JSON is the `CrossMatchOutcome` record: per-catalog coverage state, propagated
matches with separation and posterior, identity tiers, global
`known_object_probability`, coverage utility, solar-system screen, evidence
state, and `algorithm_version`.

## Configuration

`config.example.yaml` is the authoritative default. Key sections:

- `catalogs`: per-catalog `q_over_n` (provisional), coverage weight, aggregator
  flag (NED/SIMBAD), MPC ephemeris sigma.
- `hypothesis_priors`: prior over the 7 mutually exclusive hypotheses; must sum
  to 1.0 (validated at load). `known_hypotheses` defines the global known set
  (pi_K = 0.03).
- `dependency_groups`: `ir_pair` groups 2MASS+AllWISE (weight 0.6) so their
  evidence is not double-counted.
- `epochs`: candidate epoch handling (propagation thresholds are provisional,
  see `TODO.md`).
- `fixture_dir`: recorded responses (relative paths resolve against the config
  file's directory).

## Unit conventions

- All positional covariances are **arcsec^2** in the candidate-centered tangent
  plane (xi = dRA * cos(dec), eta = dDec), matching parent architecture
  §4.5 `covariance_arcsec2`.
- Proper motions are **mas/yr** in fixtures; epoch propagation divides by 1000.
- Reference epochs: Gaia DR4 = J2017.5, DR3 = J2016.0 (read from fixtures,
  never inferred; a matched Gaia fixture without a valid `ref_epoch` is a hard
  error). MPC ephemeris positions are epoch-of-date (`ref_epoch: null`).
- Identity tier boundaries are inclusive at the lower edge: AMBIGUOUS >= 0.10,
  PROBABLE >= 0.90, CONFIRMED >= 0.995 (global `known_object_probability`).

## Fixtures

Fixture files are authoritative and content-addressed by SHA-256; every query
result carries `query_manifest_uri` (`astra-fixture://<relative path>`) and
`response_sha256`. To add a scenario:

1. Add `tests/fixtures/candidates/<candidate_id>.json` (schema
   `astra.candidate.v1`; missing fields are reported together by the loader).
2. Add `tests/fixtures/catalogs/<catalog>_<candidate_id>.json` per catalog with
   `coverage_state` from the `CoverageState` enum and matches carrying
   position, covariance (arcsec^2), morphology, ref_epoch, proper motion.
3. Regenerate or hand-edit; the engine and adapters validate schema strictly
   and fail loudly (`FixtureError`, `CandidateLoadError`).

## Design notes

- **Epoch propagation** (`epoch.py`): tangent-plane math inside documented
  bounds (baseline, |dec|, PM shift); 3D heliocentric space-motion fallback
  outside them; missing PM holds position and inflates covariance; records
  without a reference epoch pass through unchanged (`as_is`).
- **Scoring** (`likelihood.py`): Gaussian positional LR with q/n density ratio;
  many-way posterior over mutually exclusive hypotheses; prior sensitivity
  table (priors are learned, never a universal 0.5 - parent §3.7).
- **Dependency groups** (`dependency_groups.py`): per-group conservative (max)
  log-LR, weighted combination into the global known logit; aggregator catalogs
  (NED/SIMBAD) are suppressed when another required catalog already matched.
- **Solar-system screen**: MPC match => POSSIBLE_MOVING_OBJECT; non-terminal
  or unavailable MPC coverage => SCREENING_UNAVAILABLE (parent §3.7 taxonomy);
  otherwise SCREENED_CLEAR.
- **Eligibility** (`engine.evaluate_unidentified_eligibility`): the six
  automated conditions of parent §3.7; the human gate is always PENDING and
  bound to the evidence hash.

See `TODO.md` for provisional constants, scaffold simplifications, and items
deferred to calibration.

## Live mode (Phase 2 Option B PoC)

Per-catalog `mode: fixture | live` (default `fixture` — the offline path is
unchanged; the 60 fixture-mode tests stay green). Live adapters
(`src/crossmatch/live/`) query the catalog TAP service over HTTP under the
parent §3.2 local safety budgets, with a token-bucket rate limiter, an
in-memory TTL cache keyed by release+ADQL+region, and the §3.3 retry policy
(full jitter, ≤ 8 attempts, Retry-After honored beyond the cap, circuit
breaker 5 failures/60 s → half-open 60 s). **All 6 required catalogs are
implemented**: Gaia DR4 + SIMBAD first (PoC), then 2MASS + AllWISE (IRSA
TAP), NED (TAP `objdir`, strict 1 query/s AND single-automated-query
concurrency=1), and MPC (single-object `get-orb` JSON; missing covariance
or stale ephemeris → SCREENING_UNAVAILABLE, never automatic clearance).
All 6 adapters share `live/base.py`
(`LiveQueryAdapterBase`) - gaia/simbad moved onto it in Tract 4 (pure
refactor; query construction, row mapping, the DR4/simbad-live release
defaults, and SIMBAD's own snapshot contract are unchanged). The engine is
mode-transparent (`build_adapters` selects the fixture or live adapter per
catalog). Design decisions D1–D11 and the PoC boundaries live
in `PHASE2_LIVE_CATALOG_SCOPE.md` (repo root). Tests run against an offline
mock TAP/HTTP server (`tests/live_mock.py`) — no real network at test time.

VOTable parsing covers TABLEDATA and BINARY2 (stdlib-only decoder in
`live/tap_client.py`, wire model cross-checked against `astropy.io.votable`
8.0.3 - post-queue cleanup, 2026-12-17). Legacy BINARY (pre-1.3) and array
columns raise `TapError` explicitly (documented boundaries; the adapter
reports QUERY_FAILED with a reason, never a silent zero).

## Live validation (first-live-run)

`scripts/live_validation.py` exercises the six live catalog adapters against the
real services at 3C 273 (+ negative control) through the real config/loader/
adapter path, with TAP_SCHEMA discovery first. It is a LIVE-network script (unit
tests stay offline). Run:

    cd services/crossmatch
    PYTHONPATH=src .venv/Scripts/python.exe scripts/live_validation.py

Output: `live-validation/crossmatch_live.txt` (small text summary). See
`LIVE_VALIDATION_REPORT.md` (repo root) for the 2026-12-18 results + recorded
contract mismatches (Gaia/NED 400, MPC 501, SIMBAD SSL, 2MASS/AllWISE table names).

### SIMBAD live mode - SSL trust store

The live SIMBAD adapter can fail with `SSL: CERTIFICATE_VERIFY_FAILED` when the
Python environment lacks a CA bundle covering simbad.cds.unistra.fr (the
crossmatch package is stdlib-only by design, so it does not bundle certifi).
Workarounds (no adapter change): set `SSL_CERT_FILE` to a CA bundle (e.g. the
path from `python3 -c "import certifi; print(certifi.where())"` after
`pip install certifi`), or add certifi as a disclosed dependency and route
`http_client._default_opener` through `ssl.create_default_context(cafile=...)`.
