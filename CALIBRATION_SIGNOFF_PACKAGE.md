# Calibration Sign-Off Package (consolidated)

**Purpose.** One consolidated instrument for the astronomer / calibration owner
to review and approve every provisional constant in the ASTRA codebase before
production. This package supersedes nothing - it consolidates
`PHASE1_CALIBRATION_CHECKLIST.md` (Appendix B.6) together with the Phase-2
modules that checklist does not cover (exoplanet, reporting, persistence,
live-catalog), which carry their own provisional constants in their
`config.example.yaml` / `TODO.md`.

**No invented values.** Every row is transcribed from a cited source file
(the Phase-1 rows from `PHASE1_CALIBRATION_CHECKLIST.md`, whose values were
themselves transcribed from each module's committed `config.example.yaml`; the
Phase-2 rows from the named `config.example.yaml` line). Where a value is a
parent-fixed constant rather than a config choice, it is **excluded** from the
sign-off table by the same rule the checklist applies (task R5) and noted in
the module footnote.

**Sign-off status.** `Approved (Y/N)` = `N` and `Date` = `—` on every row
means "not yet reviewed" (the checklist's `____`). Flip to `Y` + date on
review.

## Master table (108 rows: 86 Phase-1 + 22 Phase-2)

| Module | Key | Current value | Source file | Provisional reason | Calibrating data needed | Owner | Approved (Y/N) | Date | Notes |
|---|---|---|---|---|---|---|---|---|---|
| crossmatch | catalogs.gaia_dr4.q_over_n | 200.0 | services/crossmatch/config.example.yaml | Scaffold constant, bumped from 100 so a peak Gaia LR clears the CONFIRMED boundary (0.995) at the global known prior 0.03; "pending calibration (TODO.md)" | Source-specific q/n curves from held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | catalogs.twomass.q_over_n | 20.0 | services/crossmatch/config.example.yaml | Provisional scaffold constant | Held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | catalogs.allwise.q_over_n | 10.0 | services/crossmatch/config.example.yaml | Provisional scaffold constant | Held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | catalogs.ned.q_over_n | 2.0 | services/crossmatch/config.example.yaml | Provisional scaffold constant | Held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | catalogs.simbad.q_over_n | 2.0 | services/crossmatch/config.example.yaml | Provisional scaffold constant | Held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | catalogs.mpc.q_over_n | 5.0 | services/crossmatch/config.example.yaml | Provisional scaffold constant | Held-out truth matches | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.NO_COUNTERPART | 0.90 | services/crossmatch/config.example.yaml | "Parent section 3.7 hypothesis priors. PROVISIONAL: must be calibrated" | Learned priors from held-out truth set | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.CHANCE_ALIGNMENT | 0.045 | services/crossmatch/config.example.yaml | Scaffold-corrected value (1.005 rejected by validator); parent fixes no values | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.SAME_ASTROPHYSICAL_OBJECT | 0.02 | services/crossmatch/config.example.yaml | Provisional prior | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.KNOWN_TRANSIENT | 0.005 | services/crossmatch/config.example.yaml | Provisional prior | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.HOST_OR_RELATED_OBJECT | 0.02 | services/crossmatch/config.example.yaml | Provisional prior | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.FOREGROUND_BACKGROUND | 0.005 | services/crossmatch/config.example.yaml | Provisional prior | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | hypothesis_priors.KNOWN_SOLAR_SYSTEM_OBJECT | 0.005 | services/crossmatch/config.example.yaml | Provisional prior | Learned priors | UNASSIGNED | N | — |  |
| crossmatch | dependency_groups.ir_pair.weight | 0.6 | services/crossmatch/config.example.yaml | "PROVISIONAL weights pending held-out fitting" (logit-space group combination, combine max) | Held-out fitting of correlated-source likelihoods | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.tangent_plane_max_baseline_years | 10.0 | services/crossmatch/config.example.yaml | "Thresholds are provisional" (pending real proper motions) | Real proper-motion validation | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.near_pole_abs_dec_deg | 80.0 | services/crossmatch/config.example.yaml | Provisional (tangent-plane validity bound) | Real proper-motion validation | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.tangent_plane_max_shift_arcsec | 3600.0 | services/crossmatch/config.example.yaml | Provisional (1 degree of great-circle shift) | Real proper-motion validation | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.parallax_significant_mas | 1.0 | services/crossmatch/config.example.yaml | Provisional | Real parallax validation | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.parallax_significant_sigma | 10.0 | services/crossmatch/config.example.yaml | Provisional | Real parallax validation | UNASSIGNED | N | — |  |
| crossmatch | epoch_propagation.missing_pm_uncertainty_arcsec | 0.1 | services/crossmatch/config.example.yaml | Provisional default when a fixture omits proper motion | Real proper-motion uncertainties | UNASSIGNED | N | — |  |
| crossmatch | catalogs.mpc.ephemeris_sky_sigma_arcsec | 1.0 | services/crossmatch/config.example.yaml | "Provisional default ephemeris sky sigma when a fixture omits it" | Validated real ephemerides | UNASSIGNED | N | — |  |
| triage | weights.anomaly | 0.30 | services/triage/config.example.yaml | B.6: initial value pending calibration; must sum to 1.0 within 1e-9 | Calibration-owner review; held-out priority ranking data | H. Dewmina (provisional) | N | — |  |
| triage | weights.class_utility | 0.20 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | weights.rarity | 0.15 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | weights.urgency | 0.15 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | weights.feasibility | 0.10 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | weights.evidence_quality | 0.10 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | queue_boundaries.p0 | 0.85 | services/triage/config.example.yaml | "Provisional queue-service objectives, not science truths (B.6)" | Queue-service objective review | H. Dewmina (provisional) | N | — |  |
| triage | queue_boundaries.p1 | 0.70 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | queue_boundaries.p2 | 0.50 | services/triage/config.example.yaml | B.6 provisional | Same | H. Dewmina (provisional) | N | — |  |
| triage | exploration.review_rate | 0.05 | services/triage/config.example.yaml | Exploration reserve (§3.6 names 5%; config value is the service-policy tunable) | Queue-capacity review | H. Dewmina (provisional) | N | — |  |
| triage | exploration.auto_reject_rate | 0.01 | services/triage/config.example.yaml | Exploration reserve (§3.6 names 1%; config value is the service-policy tunable) | Queue-capacity review | H. Dewmina (provisional) | N | — |  |
| triage | stale_caps.max_attempts | 3 | services/triage/config.example.yaml | "Stale caps (Appendix B.1, provisional): 3 attempts / 24 hours" | Recovery-policy review (B.1) | H. Dewmina (provisional) | N | — |  |
| triage | stale_caps.max_age_hours | 24 | services/triage/config.example.yaml | B.1 provisional | Recovery-policy review (B.1) | H. Dewmina (provisional) | N | — |  |
| triage | penalties.low_real_probability | 0.10 | services/triage/config.example.yaml | "3.6 names them; magnitudes are config-chosen provisional" | Calibration-owner review of penalty magnitudes | H. Dewmina (provisional) | N | — |  |
| triage | penalties.artifact_threshold | 0.50 | services/triage/config.example.yaml | "ARTIFACT_CLOSED cutoff; parent fixes no number" | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| triage | penalties.incomplete_coverage | 0.10 | services/triage/config.example.yaml | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| triage | penalties.stale_evidence | 0.20 | services/triage/config.example.yaml | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| triage | penalties.crowded_field | 0.05 | services/triage/config.example.yaml | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| triage | penalties.sso_screen_unavailable | 0.15 | services/triage/config.example.yaml | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| anomaly | conformal.alpha | 0.05 | services/anomaly/config.example.yaml | Conformal risk-control level; B.6 provisional | Held-out calibration curves (conformal quantiles) | H. Dewmina (provisional) | N | — |  |
| anomaly | feature_bounds.combined_snr | min 0.0, max 1000.0 | services/anomaly/config.example.yaml | Scaffold bounds for distribution-shift abstention | Real feature distributions of the survey | H. Dewmina (provisional) | N | — |  |
| anomaly | feature_bounds.sharpness | min 0.0, max 1.0 | services/anomaly/config.example.yaml | Scaffold bounds | Real feature distributions | H. Dewmina (provisional) | N | — |  |
| anomaly | feature_bounds.fwhm_arcsec | min 0.0, max 30.0 | services/anomaly/config.example.yaml | Scaffold bounds | Real feature distributions | H. Dewmina (provisional) | N | — |  |
| anomaly | feature_bounds.amplitude | min 0.0, max 10.0 | services/anomaly/config.example.yaml | Scaffold bounds (integration synthesizes amplitude as log10(1+flux_njy) to fit) | Real feature distributions | H. Dewmina (provisional) | N | — |  |
| anomaly | known_but_anomalous.density_threshold | 0.60 | services/anomaly/config.example.yaml | Crowded-field tri-state threshold (task R8); scaffold | Real local-density statistics | H. Dewmina (provisional) | N | — |  |
| anomaly | known_but_anomalous.known_probability_min | 0.995 | services/anomaly/config.example.yaml | Config tags it "provisional; mirrors the parent section 3.6" auto-close boundary - sign-off confirms the MIRROR, not the value | Parent §3.6 boundary (fixed); mirror confirmation | H. Dewmina (provisional) | N | — |  |
| anomaly | known_but_anomalous.anomaly_min | 0.50 | services/anomaly/config.example.yaml | Scaffold gate for the known-but-anomalous flag | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| anomaly | priority_inputs.class_utility | 0.5 | services/anomaly/config.example.yaml | Scaffold default (§4.5 carries no fields for it - integration TODO gap-1) | Calibration-owner review | H. Dewmina (provisional) | N | — |  |
| anomaly | priority_inputs.rarity | 0.5 | services/anomaly/config.example.yaml | Scaffold default | Same | H. Dewmina (provisional) | N | — |  |
| anomaly | priority_inputs.urgency | 0.5 | services/anomaly/config.example.yaml | Scaffold default | Same | H. Dewmina (provisional) | N | — |  |
| anomaly | priority_inputs.feasibility | 0.5 | services/anomaly/config.example.yaml | Scaffold default | Same | H. Dewmina (provisional) | N | — |  |
| anomaly | priority_inputs.evidence_quality | 0.5 | services/anomaly/config.example.yaml | Scaffold default | Same | H. Dewmina (provisional) | N | — |  |
| diffextract | detection.snr_threshold | 5.0 | services/diffextract/config.example.yaml | Nominal S/N; "production thresholds are [calibrated later]" (config comment) | Noise characterization + injection-recovery on real data | UNASSIGNED | N | — |  |
| diffextract | detection.min_npixels | 3 | services/diffextract/config.example.yaml | Scaffold | Noise characterization | UNASSIGNED | N | — |  |
| diffextract | detection.max_npixels | 2000 | services/diffextract/config.example.yaml | Scaffold | Source-size statistics | UNASSIGNED | N | — |  |
| diffextract | detection.deblend_nlevels | 8 | services/diffextract/config.example.yaml | Scaffold | Blend statistics | UNASSIGNED | N | — |  |
| diffextract | detection.multi_scale_sigs | [1.0, 2.0] | services/diffextract/config.example.yaml | Scaffold Gaussian scales (pixels) | PSF/seeing characterization | UNASSIGNED | N | — |  |
| diffextract | detection.merge_radius_pix | 2.0 | services/diffextract/config.example.yaml | Scaffold dedup radius across scales/polarities | PSF/seeing characterization | UNASSIGNED | N | — |  |
| diffextract | registration.max_residual_arcsec | 0.5 | services/diffextract/config.example.yaml | BAD_ASTROMETRY threshold (R2/R6); scaffold | Registration quality validation | UNASSIGNED | N | — |  |
| diffextract | registration.max_shift_pix | 8.0 | services/diffextract/config.example.yaml | Cap for the scipy-based shift; scaffold | Registration quality validation | UNASSIGNED | N | — |  |
| diffextract | reference.sigma_clip_sigma | 3.0 | services/diffextract/config.example.yaml | Sigma-clip stack parameters; scaffold | Real reference-stack statistics | UNASSIGNED | N | — |  |
| diffextract | reference.sigma_clip_iterations | 5 | services/diffextract/config.example.yaml | Scaffold | Real reference-stack statistics | UNASSIGNED | N | — |  |
| diffextract | reference.contamination_fraction | 0.01 | services/diffextract/config.example.yaml | Max clipped-pixel fraction before rejection; scaffold | Real reference-stack statistics | UNASSIGNED | N | — |  |
| diffextract | differencing.psf_match_inflation | 0.10 | services/diffextract/config.example.yaml | Scaffold kernel inflation | PSF-matching validation | UNASSIGNED | N | — |  |
| diffextract | differencing.kernel_sigma_max | 6.0 | services/diffextract/config.example.yaml | Gaussian kernel sigma cap (pixels); scaffold | PSF-matching validation | UNASSIGNED | N | — |  |
| diffextract | differencing.kernel_size_factor | 6 | services/diffextract/config.example.yaml | Kernel half-size = factor * sigma; scaffold | PSF-matching validation | UNASSIGNED | N | — |  |
| diffextract | psf.science_sigma_pix | 2.0 | services/diffextract/config.example.yaml | Scaffold PSF width estimate | Real PSF characterization | UNASSIGNED | N | — |  |
| diffextract | psf.reference_sigma_pix | 2.0 | services/diffextract/config.example.yaml | Scaffold PSF width estimate | Real PSF characterization | UNASSIGNED | N | — |  |
| diffextract | psf.width_ratio_min | 0.80 | services/diffextract/config.example.yaml | PSF_MISMATCH kernel width ratio bound (R6); scaffold | PSF-matching validation | UNASSIGNED | N | — |  |
| diffextract | psf.width_ratio_max | 1.25 | services/diffextract/config.example.yaml | Scaffold bound | PSF-matching validation | UNASSIGNED | N | — |  |
| diffextract | photometry.aperture_radii_pix | [2.0, 3.0, 4.0, 5.0, 6.0] | services/diffextract/config.example.yaml | Scaffold aperture set (R5) | Curve-of-growth on real PSFs | UNASSIGNED | N | — |  |
| diffextract | photometry.small_aperture_pix | 3.0 | services/diffextract/config.example.yaml | Scaffold | Curve-of-growth on real PSFs | UNASSIGNED | N | — |  |
| diffextract | photometry.bg_inner_pix | 8.0 | services/diffextract/config.example.yaml | Scaffold background annulus | Real sky statistics | UNASSIGNED | N | — |  |
| diffextract | photometry.bg_outer_pix | 12.0 | services/diffextract/config.example.yaml | Scaffold background annulus | Real sky statistics | UNASSIGNED | N | — |  |
| diffextract | photometry.kron_factor | 2.5 | services/diffextract/config.example.yaml | Scaffold Kron factor | Real source profiles | UNASSIGNED | N | — |  |
| diffextract | photometry.limiting_sigma | 5.0 | services/diffextract/config.example.yaml | Mirrors the parent §4.3 5-sigma limiting-flux formula; config tags it provisional globally - sign-off confirms the MIRROR, not the value | Parent §4.3 formula (fixed) | UNASSIGNED | N | — |  |
| diffextract | photometry.adu_to_njy | 10.0 | services/diffextract/config.example.yaml | "Provisional instrument scale" (config comment) | Real instrument calibration | UNASSIGNED | N | — |  |
| diffextract | photometry.zeropoint_ab | 27.5 | services/diffextract/config.example.yaml | Provisional instrument scale | Real instrument calibration | UNASSIGNED | N | — |  |
| diffextract | quality.saturation_level_adu | 60000.0 | services/diffextract/config.example.yaml | Default saturation level (ADU); scaffold | Real detector characterization | UNASSIGNED | N | — |  |
| diffextract | quality.systematic_floor_arcsec | 0.01 | services/diffextract/config.example.yaml | "Systematic astrometric floor... provisional" (config comment; §4.3) | Real astrometric validation | UNASSIGNED | N | — |  |
| diffextract | injection_recovery.position_tolerance_pix | 1.0 | services/diffextract/config.example.yaml | Validation tolerance; scaffold | Injection-recovery matrix on real data (§8.2) | UNASSIGNED | N | — |  |
| diffextract | injection_recovery.flux_tolerance_fraction | 0.10 | services/diffextract/config.example.yaml | Validation tolerance; scaffold | Injection-recovery matrix on real data (§8.2) | UNASSIGNED | N | — |  |
| integration | Scenario selection | `no_match_everywhere` (the only valid scenario) | services/integration/config.example.yaml | All six catalogs answer NO_MATCH_WITHIN_COVERAGE; exercises the COMPLETE/NO_MATCH path only. Stress scenarios (query_failed, outside_footprint, masked_or_shallow, stale_snapshot, below_floor) were added in Phase 2 validation under `fixtures/catalogs/` | More scenarios as crossmatch truth data arrives | n/a (scope) | N | — |  |
| integration | Synthesized model-fixture scores | real_probability 0.97, anomaly_score 0.85, ood_score 0.15 | services/integration/config.example.yaml | Scenario values synthesized for the fixture models (integration TODO deferred-3), NOT calibrated measurements | Real calibrated model outputs (Appendix B.6 sign-off first) | n/a (inherits anomaly owner) | N | — |  |
| integration | Feature synthesis parameters | sharpness = axis-ratio proxy; fwhm_arcsec = 2 * a_arcsec; amplitude = log10(1 + flux_njy) | services/integration/config.example.yaml | Documented bridge approximations to fit anomaly's configured feature bounds (integration TODO deferred-1) | Engineered features from the real feature pipeline | n/a (inherits anomaly owner) | N | — |  |
| exoplanet | preprocessing.outlier_sigma | 5.0 | services/exoplanet/config.example.yaml:19 | [PROVISIONAL] outlier clip sigma (lightkurve example uses 5.0) | noise characterization on real light curves | UNASSIGNED | N | — | parent §3.8 does not fix this value |
| exoplanet | bls.frequency_oversample | 5 | services/exoplanet/config.example.yaml:33 | [PROVISIONAL] BLS grid resolution | BLS grid convergence on real transits | UNASSIGNED | N | — |  |
| exoplanet | bls.phase_offsets | 300 | services/exoplanet/config.example.yaml:34 | [PROVISIONAL] BLS grid resolution | BLS grid convergence on real transits | UNASSIGNED | N | — |  |
| exoplanet | bls.duration_grid_size | 10 | services/exoplanet/config.example.yaml:35 | [PROVISIONAL] BLS grid resolution | BLS grid convergence on real transits | UNASSIGNED | N | — |  |
| exoplanet | bls.refine_factor | 10 | services/exoplanet/config.example.yaml:36 | [PROVISIONAL] BLS grid resolution | BLS grid convergence on real transits | UNASSIGNED | N | — |  |
| exoplanet | bls.phase_bins | 400 | services/exoplanet/config.example.yaml:37 | [PROVISIONAL] BLS grid resolution | BLS grid convergence on real transits | UNASSIGNED | N | — |  |
| exoplanet | bls.quality_concentration_max | 0.5 | services/exoplanet/config.example.yaml:38 | [PROVISIONAL] max in-transit fraction sharing one quality flag | real quality-flag statistics | UNASSIGNED | N | — |  |
| exoplanet | vetting.contamination_ratio_flag | 0.5 | services/exoplanet/config.example.yaml:54 | [PROVISIONAL] flux-weighted neighbor fraction above which depth dilutes | real contamination statistics | UNASSIGNED | N | — |  |
| exoplanet | vetting.vshape_slope_threshold | 0.5 | services/exoplanet/config.example.yaml:56 | [PROVISIONAL] V-shape ingress/egress slope threshold (no parent number) | real V-shape / EB discrimination | UNASSIGNED | N | — |  |
| reporting | voevent.authority | ivo://astra.example.fixture | services/reporting/config.example.yaml:31 | configured FIXTURE placeholder; production requires a registered IVOA authority (§9.4) | IVOA authority registration | UNASSIGNED | N | — |  |
| reporting | voevent.role | TEST | services/reporting/config.example.yaml:32 | role=test until production approval (§9.4) | production approval | UNASSIGNED | N | — |  |
| reporting | report.discovery_or_rediscovery_pending | UNRESOLVED_PENDING_REGISTRY_CHECK | services/reporting/config.example.yaml:19 | §4.6 vocabulary unresolved until the registry check | registry check resolution | UNASSIGNED | N | — |  |
| reporting | naming.default_year | 2026 | services/reporting/config.example.yaml:36 | fixture default | production year | UNASSIGNED | N | — |  |
| reporting | naming.min_sequence_width | 6 | services/reporting/config.example.yaml:37 | §9.2 width is a minimum, not a cap | — | UNASSIGNED | N | — | parent §9.2 |
| reporting | pdf.page_width_pt / page_height_pt / font_size_pt / margin_pt | 612 / 792 / 10 / 54 | services/reporting/config.example.yaml:41-44 | minimal single-page PDF (D5); production target is §9.4 Playwright rendering | production PDF rendering | UNASSIGNED | N | — |  |
| reporting | report.defaults (observatory / instrument / observer_program) | Roman simulated validation product / WFI / ASTRA science validation | services/reporting/config.example.yaml:24-26 | §4.6 example values used as fixture defaults | real report metadata | UNASSIGNED | N | — |  |
| persistence | database.path | persistence.sqlite3 | services/persistence/config.example.yaml:11 | SQLite scaffold; PostgreSQL migration deferred (PHASE2_PERSISTENCE_SCOPE D1/D9) | production Postgres | UNASSIGNED | N | — |  |
| persistence | pragmas.journal_mode | WAL | services/persistence/config.example.yaml:23 | scaffold performance knob | production tuning | UNASSIGNED | N | — |  |
| persistence | pragmas.synchronous | NORMAL | services/persistence/config.example.yaml:24 | scaffold performance knob | production tuning | UNASSIGNED | N | — |  |
| crossmatch/live | live.rate_limit_per_s | 1.0 | services/crossmatch/config.example.yaml:48 (+per-catalog) | parent §3.2 local safety budget (operational, not a science threshold) | — (operational) | UNASSIGNED | N | — | operational |
| crossmatch/live | live.timeout_s | 30.0 | services/crossmatch/config.example.yaml:49 | operational TAP timeout | — (operational) | UNASSIGNED | N | — | operational |
| crossmatch/live | live.cache_ttl_s | 3600.0 | services/crossmatch/config.example.yaml:51 | operational response-cache TTL | — (operational) | UNASSIGNED | N | — | operational |

### Module footnotes (parent-fixed values excluded from sign-off)

- **crossmatch / triage:** tier boundaries 0.10 / 0.90 / 0.995, `coverage_utility_floor`
  0.80, auto-close 0.995, the six §3.7 unidentified-eligibility thresholds, penalty
  floors, and the MPC aperture clip mirror parent §3.7 / Phase-1 Appendix B.5 and are
  excluded (see the checklist's per-module "parent-fixed" notes).
- **anomaly:** `score_semantics_version`, model-version strings, `engine.seed`,
  `engine.top_k` are reproducibility / contract constants, not thresholds.
  `known_but_anomalous.known_probability_min` 0.995 mirrors the parent §3.6
  auto-close boundary - sign-off confirms the MIRROR, not the value.
- **diffextract:** HEALPix `nside` 64 + ring ordering, `engine.seed`, version
  strings, and `difference_sign` are parameterization / contract constants.
  `photometry.limiting_sigma` 5.0 mirrors the parent §4.3 5-sigma formula -
  sign-off confirms the MIRROR, not the value.
- **integration:** the harness defines NO independent science thresholds; its rows
  are scope notes. The synthesized model-fixture scores (real_probability 0.97 /
  anomaly_score 0.85 / ood_score 0.15) are scenario values, NOT calibrated
  measurements, and must not be read as evidence of model calibration.
- **exoplanet:** SDE gates (`bls.sde_min` 7.0, `tls.sde_min` 7.1), `depth_snr_min`
  8.0, `min_transits` 3 / 2, odd/even Z_oe (3.0 / 5.0), centroid Z (3.0 / 5.0),
  `secondary_eclipse_reject` 5.0, `contamination_radius_arcsec` 60.0,
  `p_planet_candidate_threshold` 0.80, and the registry tiers + period-tolerance
  are all `[PARENT]` §3.8 / `tier_confirmed` mirrors - excluded. `classifier.model_version`
  `transit-vetter-6` is a fixture-model pin, not a threshold.
- **persistence:** `pragmas.foreign_keys: true` is a correctness requirement
  (§4.7 FK enforcement), not a provisional choice.
- **crossmatch/live:** rate limit / timeout / cache TTL are parent §3.2 operational
  safety budgets, recorded for completeness - they are not science calibration items.

## Ownerless items (assign an astronomer owner before sign-off)

- **crossmatch**: 21 row(s) - no recorded calibration owner; assign an astronomer before sign-off.
- **crossmatch/live**: 3 row(s) - no recorded calibration owner; assign an astronomer before sign-off.
- **diffextract**: 30 row(s) - no recorded calibration owner; assign an astronomer before sign-off.
- **exoplanet**: 9 row(s) - no recorded calibration owner; assign an astronomer before sign-off.
- **persistence**: 3 row(s) - no recorded calibration owner; assign an astronomer before sign-off.
- **reporting**: 7 row(s) - no recorded calibration owner; assign an astronomer before sign-off.

The triage and anomaly configs record an owner
("H. Dewmina (provisional; astronomer approval required before production)").
Every row marked **UNASSIGNED** above - the entire crossmatch and diffextract
Phase-1 blocks plus all Phase-2 module rows - has **no recorded owner** and
needs one assigned before it can be signed off.

## Sign-off block

| Field | Value |
|---|---|
| Reviewer name | __________ |
| Role | __________ (astronomer / calibration owner) |
| Date | __________ |

**Statement:** "I have reviewed the 108 provisional constants above (across
crossmatch, triage, anomaly, diffextract, integration, exoplanet, reporting,
persistence, and live-catalog) and approve them for production / request the
following changes: ___"

**Notes for the reviewer:**
1. This is the single instrument for the Appendix B.6 calibration sign-off
   (COMPLETION_STATUS.md §6 item 1).
2. 73 of 108 rows are ownerless; assign owners first.
3. Parent-fixed values are excluded by the task R5 rule and listed in the
   module footnotes so the reviewer sees the full numeric surface.
4. The integration synthesized scores (0.97 / 0.85 / 0.15) are fixture scenario
   values, not calibration evidence.
