# Crossmatch TODO — provisional constants, scaffold simplifications, open items

Recorded per the build-plan rule: anything not fixed by parent §3.7/§4.5 or
Phase 1 §4.2 is logged here instead of being silently guessed. Nothing below
blocks Step 2; all are calibration/verification items for later phases.

## Provisional constants (config values chosen by the scaffold, not by spec)

1. **`epochs` propagation thresholds** — parent §3.7 names the triggers
   (long baselines, high proper motion, near-polar positions, significant
   parallax) but gives no numbers. Scaffold defaults in `config.example.yaml`:
   `tangent_plane_max_baseline_years: 10.0`, `near_pole_abs_dec_deg: 80.0`,
   `tangent_plane_max_shift_arcsec: 3600.0` (1 degree),
   `missing_pm_uncertainty_arcsec: 0.1`, `near_pole_rafactor_cap: 10.0`.
   Verify against parent §3.7 wording; recalibrate with real data.
2. **Per-catalog `q_over_n`** — density-ratio constants are placeholders.
   Gaia was raised 100 -> 200 so a peak fixture LR clears the CONFIRMED
   boundary (0.995) at pi_K = 0.03; other catalogs left at spec defaults.
   Must be estimated from depth/magnitude/color/Galactic-latitude background
   densities (parent §3.7) before any production use.
3. **`hypothesis_priors`** — parent §3.7 fixes no values (priors are to be
   learned and calibrated on held-out truth data). Scaffold correction:
   `CHANCE_ALIGNMENT` reduced 0.05 -> 0.045 because the original set summed
   to 1.005 (the loader rejects non-unit sums). `known_hypotheses`
   (pi_K = 0.03: SAME 0.02 + KNOWN_TRANSIENT 0.005 + SSO 0.005) unchanged.
   Full calibration pending truth data.
4. **MPC `ephemeris_sky_sigma_arcsec: 1.0`** — placeholder for the ephemeris
   uncertainty term in the MPC aperture formula.

## Scaffold simplifications (documented in code, deferred)

5. **`many_way_posterior` normalization** — hypotheses with no likelihood term
   contribute no mass to the denominator (their prior is not folded in as
   LR = 1). Documented in `likelihood.py`; full-hypothesis-set normalization
   deferred to the calibration phase.
6. **3D space-motion model** — heliocentric two-body propagation (no
   perturbations), linearized tangent-plane projection of the propagated
   state; position-velocity coupling beyond the linear term ignored. Adequate
   for scaffold baselines; replace with the exact treatment when 3D becomes
   load-bearing.
7. **MPC fixture `extra.ephemeris.sky_sigma_arcsec`** — carried through to
   `CatalogMatch.extra` but the adapter aperture uses the config value
   (`ephemeris_sky_sigma_arcsec`), not the per-fixture value. Docstring/code
   mismatch; decide which wins during calibration.
8. **Solar-system screen enum** — RESOLVED (2026-12-15, pre-push verification):
   the engine uses the parent §3.7 taxonomy verbatim — `SCREENED_CLEAR`,
   `POSSIBLE_MOVING_OBJECT`, `SCREENING_UNAVAILABLE` (engine.py
   `_solar_system_screen`; eligibility conditions 2 and 5 match parent §3.7
   rules 2 and 5). The scaffold name `NO_MPC_EPHEMERIS` never existed in
   `src/` or `tests/`; it survived only in stale README/TODO prose, now
   corrected. No code change was needed.
9. **`quality_flags`** — carried on the candidate record but no flag-based
   gating is implemented (e.g. saturated/blended exposures). Parent §4.5 may
   require flag semantics; verify and implement if so.
10. **Coverage utility** — implemented as the fraction of terminal required
    catalogs; verify against the parent §3.7 utility definition.

## Verification items

11. Re-read parent §4.5 (candidate record) and Phase 1 §4.2 (evidence-state
    fields) field-by-field against `engine.CrossMatchOutcome.to_dict()` and
    `adapter_protocol` dataclasses; the session that wrote them was compacted,
    so field-level conformance was checked against the pre-compaction reading,
    not re-verified after the epoch rewrite.
12. Fixture scenario targets (P(K) ~= 0.9966 CONFIRMED, ~= 0.03 NO_MATCH,
    AMBIGUOUS band, mover screen) are design targets chosen when generating
    fixtures; they exercise the code paths, they are not acceptance values.
13. `algorithm_version` is `astra.crossmatch.scaffold.v1`; bump when any
    scoring/propagation semantics change (evidence hashes depend on it).