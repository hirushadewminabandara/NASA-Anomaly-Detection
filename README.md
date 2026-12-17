# NASA Astronomy Anomaly Detection

Implementation-grade architecture and supporting research for an autonomous extragalactic and wide-survey anomaly-detection system, including MAST/Lightkurve exoplanet transit discovery, Solar-system contaminant screening, and human-confirmed discovery reporting.

## Contents

- `ASTRA_Implementation_Architecture.md`: system architecture, pipeline contracts, data schemas, APIs, ML/MLOps, validation, reporting, security, and web interface specification.
- `.architecture-work/`: citation ledger, retrieved primary-source research, and validation working files.
- The supplied MP4 is retained as project reference material.

## Storage

The working copy is rooted at `E:\AI PROJECT\NASA`. GitHub is the remote backup and collaboration store. Any future file larger than 90 MB must be handled with Git LFS or a GitHub release asset rather than committed as a normal Git blob.

## Status

The architecture document is complete and validated (9 Mermaid diagrams; parent §4.5 revised via Appendix C, 14 themes); its validation is recorded in `PHASE1_VALIDATION_REPORT.md`, alongside `PHASE1_CALIBRATION_CHECKLIST.md` and `PHASE1_EXIT_REVIEW.md`. The Phase 1 + Phase 2 autonomous tract queue is COMPLETE: 10 service packages (9 Python + web) with 1,064 tests (snapshot as of queue close, 2026-12-17), 8 scope notes + the WCAG audit report at the repo root, and a deployment scaffold. `COMPLETION_STATUS.md` is the authoritative status document - verified milestone history, per-package test counts, the human-only list, and the sign-off block. This README deliberately embeds no live counters (blob or test): they drift on every push, and the 698 -> 1,064 drift proved it.

Remote: GitHub (`hirushadewminabandara/NASA-Anomaly-Detection`, private), pushed as fast-forward commits per session via Composio. The local Git repository holds only early initial commits and is stale; the disk-vs-remote comparison is authoritative, not local git history.

Human-only items remain - calibration sign-off, first-live-run validation, real ML training, blind science validation, production deployment + real OIDC IdP, registry submissions, the screen-reader test, the MP4 publication decision, and small cleanups (.gitignore gaps, integration Windows-absolute path deps, BFF /health, package.json engines, e2e in CI). See `COMPLETION_STATUS.md` §6. The reference MP4 is local-only; publishing it as a release asset is a human decision.
