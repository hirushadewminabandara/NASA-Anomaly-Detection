# NASA Astronomy Anomaly Detection

Implementation-grade architecture and supporting research for an autonomous extragalactic and wide-survey anomaly-detection system, including MAST/Lightkurve exoplanet transit discovery, Solar-system contaminant screening, and human-confirmed discovery reporting.

## Contents

- `ASTRA_Implementation_Architecture.md`: system architecture, pipeline contracts, data schemas, APIs, ML/MLOps, validation, reporting, security, and web interface specification.
- `.architecture-work/`: citation ledger, retrieved primary-source research, and validation working files.
- The supplied MP4 is retained as project reference material.

## Storage

The working copy is rooted at `E:\AI PROJECT\NASA`. GitHub is the remote backup and collaboration store. Any future file larger than 90 MB must be handled with Git LFS or a GitHub release asset rather than committed as a normal Git blob.

## Status

The architecture document is complete and validated, with the parent §4.5 revision (Appendix C, 14 themes) applied; its validation is recorded in `PHASE1_VALIDATION_REPORT.md`, alongside `PHASE1_CALIBRATION_CHECKLIST.md` and `PHASE1_EXIT_REVIEW.md`, and the Phase 2 scope notes (`PHASE2_FITS_BRIDGE_SCOPE.md`, `PHASE2_LIVE_CATALOG_SCOPE.md`, `PHASE2_OIDC_SCOPE.md`, `PHASE2_WCAG_AUDIT.md`, `PHASE2_CLEANUP_SCOPE.md`) - all at the repo root.

Eight tested services across the seven packages under `services/` (the `web` package ships both a Next.js frontend and a Fastify BFF as separately tested deployables): `ingest/rapid_replay_adapter` (44 tests); `crossmatch` - fixture + live for all 6 catalogs (Gaia DR4, SIMBAD, 2MASS, AllWISE, NED, MPC), the live adapters sharing `LiveQueryAdapterBase` (146); `triage` (92); `anomaly` (146); `diffextract` - FITS cutouts via the adapter + bridge (131); `web` - Next.js + Fastify BFF with OIDC + session + CSRF, automated WCAG 2.1 AA audit clean (78: bff 50, frontend 24, e2e 4); `integration` - end-to-end chain harness (61). Snapshot as of 2026-12-17: 698 tests across the service layer (crossmatch, web, and integration re-verified this session; ingest/triage/anomaly/diffextract per the last verified sweep).

Remote: GitHub (`hirushadewminabandara/NASA-Anomaly-Detection`, private), pushed as fast-forward commits per session via Composio (current remote: 528 blobs). The local Git repository holds only early initial commits and is stale; the disk-vs-remote comparison is authoritative, not local git history.

Known remaining work: see `PHASE1_EXIT_REVIEW.md` §8 and the human-only list - calibration sign-off (86 rows / 51 unowned), real ML model training, first-live-run validation against the real catalog endpoints, blind science validation, live MAST run, production deployment + a real OIDC IdP, registry submissions, the screen-reader accessibility test, and the MP4 publication decision. The reference MP4 is local-only; publishing it as a release asset is a human decision.
