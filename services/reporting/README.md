# ASTRA Reporting Scaffold (Phase 2 Tract 7)

Standalone scaffold for the parent §9 reporting workflow: the §4.6
discovery-report schema (verbatim), Appendix B.3 canonical JSON with
`package_sha256`, JSON / VOEvent 2.0 / minimal-PDF exports, the §9.2
internal-designation naming tool, the §2.9 report state machine, and the
§9.3 two-step sign-off discipline (reviewer signs the current
`evidence_hash`; PI signs the current `package_sha256`; BOTH required before
APPROVED).

**Standalone in this tract.** It does NOT import `services/persistence` and
is not wired into crossmatch / triage / web / integration (a future tract
does that). It performs NO real registry submission (TNS / ExoFOP / NASA
Exoplanet Archive are human-only). Fully offline: fixture-backed candidates,
a fixture registry stub, and a simulated submission adapter. The decision
record is `PHASE2_REPORTING_SCOPE.md` at the repo root (D1-D11).

## Layout

```
pyproject.toml            package + pytest config (uv; PyYAML runtime, pytest dev)
config.example.yaml       every path/policy value (R14: nothing hardcoded)
src/reporting/
  config.py               typed loader; ConfigError -> CLI exit 2
  models.py               Report + blocks (§4.6 verbatim), ReportStatus enum
  canonical.py            Appendix B.3 canonical JSON + SHA-256 (self-contained)
  build_report.py         §4.5 / §4.8 candidate -> DRAFT Report; package finalize
  state_machine.py        §2.9 transitions; simulated submission + reconciliation
  signoff.py              two-step sign-off; stale detection (D8)
  export_json.py          canonical JSON export + round-trip (R7)
  export_voevent.py       VOEvent 2.0 XML (stdlib ElementTree; D4)
  export_pdf.py           minimal valid PDF, pure-Python writer (D5)
  naming.py               ASTRA-YYYY-NNNNNN + collision check (§9.2, D6)
  adapters/               fixture loaders (candidates, registry stub, anchor)
  __main__.py             CLI: --config --candidate --out-dir -> exports + summary
tests/                    pytest suite (offline; fixture-backed)
```

## Setup and tests

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+).

```bash
uv sync --extra dev
uv run --extra dev pytest -q
```

No external services, no network. `reportlab`/`fpdf2`/`lxml` are NOT
dependencies: the PDF writer is pure Python (D5) and the VOEvent export uses
stdlib `xml.etree.ElementTree` (D4). PyYAML is the only runtime dependency
(config + the YAML report anchor).

## CLI

```bash
uv run --extra dev python -m reporting \
  --config config.example.yaml \
  --candidate tests/fixtures/candidates/candidate_transient.json \
  --out-dir out/
```

Writes `report.json` (canonical), `voevent.xml`, `report.pdf` into the out
dir and prints a JSON summary (report_id, status, hashes, export URIs).
`--designation` supplies the internal designation for sources that carry
none (§4.8 transit candidates). Exit codes: `0` success, `1`
candidate/build/IO error, `2` bad config.

## Canonical JSON reproducibility (R2)

`package_sha256` is the SHA-256 of the UTF-8 canonical JSON (Appendix B.3:
12 significant decimal digits half-even, sorted keys, UTF-8 NFC, array order
preserved, NaN/Inf invalid) of the report document with the PI signature
fields nulled (the PI cannot sign a hash that includes their own signature;
reviewer fields ARE inside - D3). Same report state -> same hash; any field
change -> different hash. Derived floats (uncertainty ellipse, BJD->MJD) are
rounded to canonical precision at build time, so the JSON round-trip is
identity-stable.

## Sign-off flow (D7/D8)

```
build_report (DRAFT, package_sha256=null)
  -> export/preview (exports URIs set, package finalized)   §2.6
  -> reviewer_sign (signs current evidence_hash)  DRAFT -> REVIEWER_SIGNED
  -> pi_sign (signs current package_sha256)       REVIEWER_SIGNED -> PI_SIGNED
  -> approve (both present + fresh)               PI_SIGNED -> APPROVED
  -> submit (simulated adapter)                   APPROVED -> SUBMITTING
                                                  -> ACKNOWLEDGED / FAILED / UNKNOWN
  -> reconcile_unknown (receipt found | proven not submitted + fresh approval)
```

Edits to evidence-hash-affecting fields after signing move the report to
NEEDS_REREVIEW (§9.3.3: any edit creates a new package hash and invalidates
earlier sign-off).

## Boundaries (what this scaffold does NOT do)

- No real registry submission (TNS / ExoFOP / Archive) - human-only (D11).
- No persistence import or wiring (D10); the §4.7 `reports` /
  `report_signoffs` mapping decision is in TODO.md.
- No registered IVOA authority (configured fixture placeholder, D4).
- No production PDF rendering (§9.4 Playwright target; this is a minimal
  valid presentation PDF, D5). No committed binary PDF fixtures - tests
  generate in `tmp_path`.
- No invented report fields (§4.6 verbatim, R13); §9.1-vs-§4.6 gaps and
  provisional values are recorded in `TODO.md`.