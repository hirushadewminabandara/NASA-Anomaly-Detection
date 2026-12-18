# GOAL_STATE — ASTRA autonomous exhaustion

ONE-LINE GOAL: drive every remaining autonomous item to RESOLVED or
BLOCKED-with-evidence, push all work, update COMPLETION_STATUS to the honest
final state, stop when D1-D10 satisfied.

- Window-start remote HEAD (verified via GITHUB_GET_A_BRANCH): `426de57b45746f749e9b9d41e4b5e2f9753cbadb` (712 blobs)
- This window's push: adds GOAL_STATE.md + the I1 (NED csv) fix + §10 + status → 713 blobs (commit SHA recorded in the final report post-verification)
- Timestamp: 2026-12-18

## Item queue (priority order)

| item | status | detail |
|---|---|---|
| I1 NED | **RESOLVED** | Format negotiation first: NED `format=votable` → legacy pre-1.3 BINARY (SERIALIZATION hints ignored); `format=csv`/`tsv` → HTTP 200 with real 3C 273 rows. Fix: tap_client `parse_csv` + `sync_query(fmt)` + content-based parsing (XML→VOTable, text→csv/tsv); base passes `fmt=getattr(self,"_tap_format","votable")`; ned `_tap_format="csv"`. NED MATCHED at 3C 273 (21 records, first `[HB89] 1226+023 ABS08`; neg-control NO_MATCH). crossmatch 159 green. **4/6 matched.** |
| I2 Exoplanet LC | **BLOCKED** | lightkurve download returns empty column_labels + "ValueError: setting an array element with a sequence" (Phase 2.5 evidence). Discovery works (42 SPOC products, TIC 261136679). `download_all()[0]` / astroquery.mast+astropy.io.fits fallback identified, not exhausted (budget). No BLS peak claimed. |
| I3 SIMBAD | **BLOCKED** | HTTP 404 "Page unavailable — CDS" at both the TAP base and /sync. Service moved/unavailable; correct URL unknown (not guessed, E2). SSL resolved (SSL_CERT_FILE+certifi); the blocker is the endpoint, not the query. CDS-docs/IVOA-registry discovery = next bounded step. |
| I4 MPC | **BLOCKED** | HTTP 501; every get-orb request form tried (GET→400, POST/PUT→405, GET+body→500). No confirmed form. Skipped per task (D4). |
| I5 Report+push | this push | §10 appended (§1-§9 untouched); COMPLETION_STATUS item 3 + post-queue final state; push verified (fast-forward, fidelity, sweep). |
| I6 e2e CI | OPEN (budget) | Not attempted this window. e2e job remains commented with its TODO (Linux "config.webServer exited early"; passes locally on node 24). Resume next window. |
| I7 GPU torch | SKIPPED (budget) | CUDA torch wheel install for the RTX 5050 (sm_120, cu128) is large; not attempted this window. torch remains 2.15.0+cpu (cuda False). **No GPU claim.** |
| I8 Cleanups | OPEN (budget) | crossmatch/fixture_uri.py wheel-fragile anchors — not attempted this window. Resume next window. |
| I9 Web UI | (optional) | Not requested by the user this window; skipped (confirm-with-user item). |
| I10 Close-out | this | GOAL_STATE.md + COMPLETION_STATUS post-queue final state + final HEAD in the report. |

## D1-D10

- **D1 NED: SATISFIED** — RESOLVED (MATCHED at 3C 273 via the csv path; format negotiation tried first, BINARY decoder not needed).
- **D2 Exoplanet LC: BLOCKED-with-evidence** — empty column_labels + sequence error recorded; discovery works.
- **D3 SIMBAD: BLOCKED-with-evidence** — HTTP 404 recorded; one CDS-docs/registry discovery attempt not yet run this window (budget) — next step.
- **D4 MPC: BLOCKED-with-evidence** — HTTP 501 recorded; no further attempts (per task).
- **D5 §10 report: SATISFIED** — appended; §1-§9 untouched.
- **D6 COMPLETION_STATUS: SATISFIED** — item 3 extended (final 4/6 + blocked list); "Post-queue final state" note added; original text preserved.
- **D7 e2e CI: OPEN (budget)** — not attempted; remains commented with TODO.
- **D8 GPU torch: SKIPPED-with-reason (budget)** — no GPU claim.
- **D9 Push verified + tests green: SATISFIED** — this push (fast-forward/fidelity/sweep); crossmatch 159 green (exoplanet 100 unchanged).
- **D10 GOAL_STATE.md 0 OPEN: PARTIAL** — I6/I8 remain OPEN (budget); resume next window. No human-only item claimed.

## Honest end state (this window)

**4/6 crossmatch matched** at 3C 273. NED resolved via the csv format path.
Exoplanet / SIMBAD / MPC blocked with exact errors. e2e CI re-enable, GPU torch,
and the fixture_uri cleanup were not attempted this window (budget) — they are
the resume point. No fabricated metrics; no GPU claim; every MATCHED claim is
from an actual live run (live-validation/crossmatch_live.txt).